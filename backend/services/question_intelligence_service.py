"""Question generation, PYQ evidence and practice scoring for Phase 4.3.

Generation reuses the existing AI service and the Phase 3 syllabus context, so the
questions stay inside the uploaded syllabus. Uploaded study materials are used as
context only when words from the selected topics actually appear in them, and PYQ
examples are labelled as historical evidence rather than predictions.

Scoring is deliberately narrow: only multiple-choice questions with a stored answer
key earn marks. A written answer is saved for the student but never marked as
correct automatically.
"""

from __future__ import annotations

import hashlib
from typing import Any, Iterable

from config import (
    QB_DUPLICATE_THRESHOLD,
    QB_MATERIAL_CONTEXT_CHARS,
    QB_MAX_QUESTION_CHARS,
    QB_MIN_QUESTION_CHARS,
    QB_PYQ_CONTEXT_QUESTIONS,
    QB_TOKENS_GENERATE,
)
from errors import AiMalformedResponse, NotSubmitted, NotFound, ValidationError
from models import material as material_model
from models import pyq as pyq_model
from models import question as question_model
from services import ai_service, context_service, pyq_service

MAX_TOPIC_NAMES = 60
MAX_EXCERPT_CHARS = 2000
MAX_REVISION_ITEMS = 50
MCQ_LETTERS = "ABCDEF"


# --------------------------------------------------------------------------- #
# Small deterministic helpers
# --------------------------------------------------------------------------- #

def _similarity(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _keywords(texts: Iterable[str]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for text in texts:
        for token in pyq_service.tokens(text):
            if token in seen:
                continue
            seen.add(token)
            found.append(token)
            if len(found) >= MAX_TOPIC_NAMES:
                return found
    return found


def _window(text: str, keywords: list[str]) -> str:
    """Return the part of a document that actually talks about these topics."""
    lowered = text.lower()
    best_at = -1
    best_hits = 0
    for keyword in keywords:
        at = lowered.find(keyword)
        if at < 0:
            continue
        hits = sum(
            1 for word in keywords if word in lowered[max(0, at - 900) : at + 1300]
        )
        if hits > best_hits:
            best_hits = hits
            best_at = at
    if best_at < 0 or best_hits < 1:
        return ""
    start = max(0, best_at - 600)
    end = min(len(text), best_at + 1400)
    if start > 0:
        cut = text.find(" ", start)
        if 0 <= cut < start + 120:
            start = cut + 1
    if end < len(text):
        cut = text.rfind(" ", start, end)
        if cut > start:
            end = cut
    excerpt = text[start:end].strip()
    return excerpt[:MAX_EXCERPT_CHARS]


def _material_excerpts(
    subject_id: str, keywords: list[str]
) -> list[dict[str, str]]:
    excerpts: list[dict[str, str]] = []
    used = 0
    seen: set[str] = set()
    for row in material_model.list_materials(subject_id=subject_id):
        if row["status"] != "ready":
            continue
        text = row["extracted_text"] or ""
        if not text.strip():
            continue
        excerpt = _window(text, keywords)
        if not excerpt or excerpt in seen:
            continue
        seen.add(excerpt)
        excerpts.append({"name": row["original_name"], "excerpt": excerpt})
        used += len(excerpt)
        if used >= QB_MATERIAL_CONTEXT_CHARS:
            break
    return excerpts


def _pyq_examples(
    subject_id: str, unit_id: str, topic_id: str, marks: int
) -> list[dict[str, Any]]:
    rows = pyq_model.list_questions(
        subject_id=subject_id,
        unit_id="" if topic_id else unit_id,
        topic_id=topic_id,
        limit=pyq_model.MAX_QUESTIONS,
    )
    if not rows and (unit_id or topic_id):
        # Topic mapping is optional in Phase 4.2, so fall back to the subject and
        # still label these as historical examples, never as current questions.
        rows = pyq_model.list_questions(
            subject_id=subject_id, limit=pyq_model.MAX_QUESTIONS
        )
    if not rows:
        return []
    matching = [row for row in rows if row["marks"] == marks]
    pool = matching if len(matching) >= 3 else rows
    return pool[:QB_PYQ_CONTEXT_QUESTIONS]


def _scope(
    subject_id: str, unit_id: str | None, topic_id: str | None
) -> dict[str, Any]:
    if topic_id:
        ctx = context_service.load_topic_context(subject_id, topic_id)
        topic = {
            "id": ctx.topic_id,
            "name": ctx.topic_title,
            "unit_id": ctx.unit_id,
            "unit_number": ctx.unit_number,
            "unit_title": ctx.unit_title,
        }
        return {
            "context": ctx,
            "unit_id": ctx.unit_id,
            "topic_id": ctx.topic_id,
            "topics": [topic],
            "label": f"Unit {ctx.unit_number} · {ctx.topic_title}",
        }

    ctx = context_service.load_unit_context(subject_id, unit_id=unit_id or None)
    topics: list[dict[str, Any]] = []
    for unit in ctx.units:
        if ctx.selected_unit_id and unit["id"] != ctx.selected_unit_id:
            continue
        for name in unit["topics"]:
            topics.append(
                {
                    "id": "",
                    "name": name,
                    "unit_id": unit["id"],
                    "unit_number": unit["number"],
                    "unit_title": unit["title"],
                }
            )
    return {
        "context": ctx,
        "unit_id": ctx.selected_unit_id,
        "topic_id": "",
        "topics": topics,
        "label": ctx.scope_label,
    }


def _match_topic(
    raw_name: Any, topics: list[dict[str, Any]]
) -> dict[str, Any] | None:
    cleaned = ai_service._text(raw_name, 240)
    if not cleaned or not topics:
        return None
    wanted = set(pyq_service.tokens(cleaned))
    if not wanted:
        return None
    best: dict[str, Any] | None = None
    best_score = 0.0
    for topic in topics:
        target = set(pyq_service.tokens(topic["name"]))
        score = _similarity(wanted, target)
        if score > best_score:
            best, best_score = topic, score
    return best if best_score >= 0.5 or len(topics) == 1 else None


# --------------------------------------------------------------------------- #
# Generation
# --------------------------------------------------------------------------- #

def _prompt(
    scope: dict[str, Any],
    *,
    marks: int,
    difficulty: str,
    count: int,
    question_type: str,
    excerpts: list[dict[str, str]],
    examples: list[dict[str, Any]],
) -> str:
    names = [topic["name"] for topic in scope["topics"]]
    lines = [
        scope["context"].prompt_block(),
        "",
        f"TASK: Write exactly {count} practice question(s) for {scope['label']}.",
        f"Every question must be worth {marks} mark(s), difficulty {difficulty}, "
        f"question type {question_type}.",
        "Stay inside these syllabus topics: " + "; ".join(names[:MAX_TOPIC_NAMES]) + ".",
        "Cover different topics across the questions and never test the same point twice.",
        "These are AI-generated practice questions. They are not previous year questions, "
        "they are not official questions and they are not predictions of the examination.",
        "Never claim that the syllabus or an uploaded document contains the answer.",
    ]

    if excerpts:
        lines.extend(
            [
                "",
                "STUDY MATERIAL EXCERPTS from the student's own uploads. Use them as "
                "context only; do not claim a citation or that the document says more "
                "than the excerpt shows:",
            ]
        )
        for item in excerpts:
            lines.append(f"[{item['name']}] {item['excerpt']}")

    if examples:
        lines.extend(
            [
                "",
                "HISTORICAL PREVIOUS YEAR QUESTIONS for style and mark weight only. "
                "Never copy them and never say they will appear again:",
            ]
        )
        for row in examples:
            lines.append(
                f"- {row['exam_year']} Q{row['number']} "
                f"({row['marks'] if row['marks'] is not None else 'marks not read'} marks): "
                f"{row['text'][:600]}"
            )

    if question_type == "multiple_choice":
        lines.extend(
            [
                "",
                "For every multiple choice question provide 4 options and set "
                "correct_option to A, B, C or D.",
            ]
        )

    lines.extend(
        [
            "",
            "Return exactly one JSON object and nothing else, shaped like:",
            '{"title": "practice title", "questions": [{"text": "...", '
            f'"marks": {marks}, "difficulty": "{difficulty}", '
            f'"question_type": "{question_type}", "topic_name": "...", '
            '"explanation": "what practising this strengthens", '
            '"options": ["..."], "correct_option": "A"}], "warnings": []}',
            "Options and correct_option are only for multiple choice questions.",
        ]
    )
    return "\n".join(lines)


def _candidate(
    raw: Any,
    *,
    scope: dict[str, Any],
    marks: int,
    difficulty: str,
    question_type: str,
    warnings: list[str],
) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    text = ai_service._text(raw.get("text"), QB_MAX_QUESTION_CHARS)
    if len(text) < QB_MIN_QUESTION_CHARS:
        return None

    kind = ai_service._text(raw.get("question_type"), 30)
    if kind not in question_model.QUESTION_TYPES:
        kind = question_type

    level = ai_service._text(raw.get("difficulty"), 20).lower()
    if level not in question_model.DIFFICULTIES:
        level = difficulty

    topic = _match_topic(raw.get("topic_name"), scope["topics"])
    if scope["topic_id"]:
        topic = scope["topics"][0]

    options: list[str] = []
    correct = ""
    if kind == "multiple_choice":
        options = [
            item
            for item in ai_service._string_list(raw.get("options"), 6, 200)
            if item
        ]
        if len(options) < 2:
            warnings.append(
                "A multiple choice question without readable options was skipped."
            )
            return None
        accepted = MCQ_LETTERS[: len(options)]
        raw_correct = str(raw.get("correct_option") or "").strip().upper()
        if raw_correct[:1] in accepted:
            correct = raw_correct[:1]
        elif raw_correct.isdigit() and 1 <= int(raw_correct) <= len(options):
            correct = accepted[int(raw_correct) - 1]
        else:
            warnings.append(
                "A multiple choice question without a valid answer letter was skipped."
            )
            return None

    return {
        "unit_id": topic["unit_id"] if topic else scope["unit_id"],
        "topic_id": topic["id"] if topic and topic["id"] else (scope["topic_id"] or None),
        "unit_number": topic["unit_number"] if topic else None,
        "unit_title": topic["unit_title"] if topic else "",
        "topic_name": topic["name"] if topic else "",
        "subtopic_name": "",
        "text": text,
        "marks": marks,
        "difficulty": level,
        "question_type": kind,
        "source": "ai_generated",
        "source_pyq_question_id": None,
        "source_paper_id": None,
        "source_year": None,
        "explanation": ai_service._text(raw.get("explanation"), 600),
        "answer_reference": "",
        "options": options,
        "correct_option": correct,
        "review_status": "pending",
        "fingerprint": hashlib.sha256(
            pyq_service.normalize_text(text).encode("utf-8")
        ).hexdigest()[:32],
    }


def generate_questions(
    subject_id: str,
    *,
    unit_id: str | None = None,
    topic_id: str | None = None,
    marks: int = 8,
    difficulty: str = "medium",
    count: int = 5,
    question_type: str = "descriptive",
    include_material: bool = True,
    include_pyq: bool = True,
    save: bool = False,
) -> dict[str, Any]:
    scope = _scope(subject_id, unit_id, topic_id)
    topics = scope["topics"]
    if not topics:
        raise ValidationError(
            "This syllabus has no topics in the chosen scope, so questions cannot be "
            "built from it. Check the extracted syllabus first."
        )

    warnings: list[str] = [
        "These are AI-generated practice questions. They are not previous year "
        "questions, not official questions and not predictions of your examination."
    ]
    names = [topic["name"] for topic in topics]
    keywords = _keywords(names + [scope["label"]])

    excerpts: list[dict[str, str]] = []
    if include_material:
        excerpts = _material_excerpts(subject_id, keywords)
        if not excerpts:
            warnings.append(
                "No uploaded study material matched this scope, so the questions rely "
                "on the syllabus topics only."
            )
    examples: list[dict[str, Any]] = []
    if include_pyq:
        examples = _pyq_examples(subject_id, scope["unit_id"] or "", topic_id or "", marks)
        if not examples:
            warnings.append(
                "No previous year questions matched this scope, so no historical "
                "examples were used."
            )

    raw = ai_service.complete_json(
        [
            {"role": "system", "content": ai_service.TUTOR_SYSTEM},
            {
                "role": "user",
                "content": _prompt(
                    scope,
                    marks=marks,
                    difficulty=difficulty,
                    count=count,
                    question_type=question_type,
                    excerpts=excerpts,
                    examples=examples,
                ),
            },
        ],
        max_tokens=QB_TOKENS_GENERATE,
    )

    returned = raw.get("questions")
    if not isinstance(returned, list) or not returned:
        raise AiMalformedResponse(
            "The AI did not return readable practice questions. Try generating them again."
        )

    existing = question_model.list_questions(
        subject_id=subject_id, limit=question_model.MAX_QUESTIONS
    )
    seen = [set(pyq_service.tokens(row["text"])) for row in existing]
    candidates: list[dict[str, Any]] = []
    skipped = 0
    mark_overrides = 0
    for item in returned[: count * 3]:
        candidate = _candidate(
            item,
            scope=scope,
            marks=marks,
            difficulty=difficulty,
            question_type=question_type,
            warnings=warnings,
        )
        if candidate is None:
            skipped += 1
            continue
        tokens = set(pyq_service.tokens(candidate["text"]))
        if any(_similarity(tokens, other) >= QB_DUPLICATE_THRESHOLD for other in seen):
            skipped += 1
            continue
        seen.append(tokens)
        candidates.append(candidate)
        if isinstance(item, dict):
            raw_marks = item.get("marks")
            if raw_marks not in (None, "") and str(raw_marks).strip() != str(marks):
                mark_overrides += 1
        if len(candidates) >= count:
            break

    if mark_overrides:
        warnings.append(
            f"{mark_overrides} generated question(s) were stored at the requested "
            f"{marks} marks although the AI returned a different mark value."
        )
    if skipped:
        warnings.append(
            f"{skipped} generated question(s) were skipped because they repeated "
            "existing wording or could not be read."
        )

    saved_rows: list[dict[str, Any]] = []
    if save and candidates:
        ids = question_model.create_questions(subject_id=subject_id, rows=candidates)
        saved_rows = [
            row for row in (question_model.get_question(item) for item in ids) if row
        ]

    title = ai_service._text(raw.get("title"), 160) or (
        f"Practice · {scope['label']}"
    )
    preview = saved_rows or candidates
    return {
        "title": title,
        "subjectId": subject_id,
        "unitId": scope["unit_id"] or None,
        "unitTitle": topics[0]["unit_title"] if topics else "",
        "topicId": scope["topic_id"] or None,
        "topicTitle": topics[0]["name"] if scope["topic_id"] else "",
        "requested": count,
        "generated": len(candidates),
        "saved": len(saved_rows),
        "skipped": skipped,
        "marks": marks,
        "difficulty": difficulty,
        "questionType": question_type,
        "materialChars": sum(len(item["excerpt"]) for item in excerpts),
        "materialDocuments": len(excerpts),
        "pyqExamples": len(examples),
        "warnings": ai_service.collect_warnings(raw.get("warnings"), warnings),
        "questions": [
            question_model.question_payload(row)
            if row.get("id")
            else {
                "id": None,
                "subjectId": subject_id,
                "subjectName": scope["context"].subject_name,
                "unitId": row.get("unit_id"),
                "unitNumber": row.get("unit_number"),
                "unitTitle": row.get("unit_title") or "",
                "topicId": row.get("topic_id"),
                "topicName": row.get("topic_name") or "",
                "subtopicName": "",
                "text": row.get("text") or "",
                "marks": row.get("marks"),
                "difficulty": row.get("difficulty"),
                "questionType": row.get("question_type"),
                "source": row.get("source"),
                "sourcePyqQuestionId": None,
                "sourcePaperId": None,
                "paperName": None,
                "sourceYear": None,
                "explanation": row.get("explanation") or "",
                "answerReference": "",
                "options": list(row.get("options") or []),
                "correctOption": row.get("correct_option") or "",
                "reviewStatus": row.get("review_status") or "pending",
                "createdAt": "",
                "updatedAt": "",
            }
            for row in preview
        ],
    }


def is_duplicate(subject_id: str, text: str) -> bool:
    tokens = set(pyq_service.tokens(text))
    if not tokens:
        return False
    for row in question_model.list_questions(
        subject_id=subject_id, limit=question_model.MAX_QUESTIONS
    ):
        if _similarity(tokens, set(pyq_service.tokens(row["text"]))) >= QB_DUPLICATE_THRESHOLD:
            return True
    return False


# --------------------------------------------------------------------------- #
# PYQ evidence
# --------------------------------------------------------------------------- #

def pyq_evidence(
    subject_id: str, *, unit_id: str = "", topic_id: str = ""
) -> dict[str, Any]:
    papers = pyq_model.list_papers(subject_id=subject_id)
    rows = pyq_model.list_questions(
        subject_id=subject_id,
        unit_id="" if topic_id else unit_id,
        topic_id=topic_id,
        limit=pyq_model.MAX_QUESTIONS,
    )
    groups = pyq_model.list_groups(subject_id)
    membership: dict[str, dict[str, Any]] = {}
    for group in groups:
        for item in group.get("items") or []:
            membership[item["questionId"]] = group

    items: list[dict[str, Any]] = []
    repeated = 0
    for row in rows[:200]:
        group = membership.get(row["id"])
        appearances = int(group["appearances"]) if group else 1
        if appearances > 1:
            repeated += 1
        items.append(
            {
                "questionId": row["id"],
                "number": row["number"],
                "text": row["text"],
                "marks": row["marks"],
                "year": row["exam_year"],
                "paperName": row["paper_name"],
                "paperId": row["paper_id"],
                "unitId": row["unit_id"],
                "unitTitle": row["unit_title"],
                "topicId": row["topic_id"],
                "topicName": row["topic_name"],
                "appearances": appearances,
                "years": group["years"] if group else [row["exam_year"]],
                "repeated": appearances > 1,
                "groupId": group["id"] if group else None,
            }
        )

    analysed = len([paper for paper in papers if paper["status"] == "ready"])
    return {
        "subjectId": subject_id,
        "unitId": unit_id or None,
        "topicId": topic_id or None,
        "papersUploaded": len(papers),
        "papersAnalysed": analysed,
        "questionCount": len(items),
        "paperCount": len({item["paperId"] for item in items}),
        "repeatedCount": repeated,
        "years": sorted({int(item["year"]) for item in items if item["year"]}),
        "marks": sorted({int(item["marks"]) for item in items if item["marks"] is not None}),
        "items": items,
        "notice": (
            "Historical evidence only. A question that appeared before is not a "
            "prediction and is never guaranteed to appear in a future examination."
        ),
    }


# --------------------------------------------------------------------------- #
# Practice scoring
# --------------------------------------------------------------------------- #

def _empty_row(label: str) -> dict[str, Any]:
    return {
        "label": label,
        "total": 0,
        "attempted": 0,
        "correct": 0,
        "scorable": 0,
        "marksAvailable": 0,
        "marksObtained": 0,
    }


def evaluate_session(session: dict[str, Any]) -> dict[str, Any]:
    """Calculate only what can be calculated honestly from the saved answers."""
    questions = question_model.session_question_rows(session["id"])
    answers = {
        row["session_question_id"]: row
        for row in question_model.session_answer_rows(session["id"])
    }

    total = attempted = unanswered = marked = 0
    mcq_total = mcq_attempted = mcq_correct = mcq_incorrect = scorable = 0
    marks_available = 0
    marks_obtained = 0.0
    textual_attempted = 0
    unscored_mcq = 0
    missing_marks = 0
    topics: dict[str, dict[str, Any]] = {}
    difficulties: dict[str, dict[str, Any]] = {}
    revision: list[dict[str, Any]] = []

    for item in questions:
        total += 1
        answer = answers.get(item["id"])
        answered = bool(
            answer
            and (
                (answer["answer"] or "").strip()
                or (answer["selected_option"] or "").strip()
            )
        )
        is_mcq = item["question_type"] == "multiple_choice"
        key = (item["correct_option"] or "").strip().upper()
        selected = (
            (answer["selected_option"] or "").strip().upper() if answer else ""
        )
        can_score = is_mcq and bool(key)
        correct = can_score and selected == key
        marks = item["marks"]

        if is_mcq:
            mcq_total += 1
        if answered:
            attempted += 1
            if not is_mcq:
                textual_attempted += 1
            if is_mcq:
                mcq_attempted += 1
        else:
            unanswered += 1
        if answer and answer["marked_for_review"]:
            marked += 1
        if can_score:
            scorable += 1
        if marks is not None:
            marks_available += int(marks)
        else:
            missing_marks += 1
        if correct:
            mcq_correct += 1
            marks_obtained += float(marks or 0)
        elif is_mcq and answered and can_score:
            mcq_incorrect += 1
        elif is_mcq and answered and not can_score:
            unscored_mcq += 1

        topic_label = item["topic_name"] or "Unmapped topic"
        topic_row = topics.setdefault(topic_label, _empty_row(topic_label))
        level = item["difficulty"] or "medium"
        level_row = difficulties.setdefault(level, _empty_row(level))
        for row in (topic_row, level_row):
            row["total"] += 1
            if answered:
                row["attempted"] += 1
            if can_score:
                row["scorable"] += 1
            if marks is not None:
                row["marksAvailable"] += int(marks)
            if correct:
                row["correct"] += 1
                row["marksObtained"] += float(marks or 0)

        reason = ""
        if not answered:
            reason = "Not answered"
        elif is_mcq and can_score and not correct:
            reason = "Multiple choice answer incorrect"
        elif is_mcq and not can_score:
            reason = "Answer key missing, so this question was not scored"
        elif answer and answer["marked_for_review"]:
            reason = "Marked for review"
        if reason and len(revision) < MAX_REVISION_ITEMS:
            revision.append(
                {
                    "itemId": item["id"],
                    "number": item["position"] + 1,
                    "text": item["text"][:300],
                    "marks": marks,
                    "topicName": item["topic_name"] or "",
                    "reason": reason,
                }
            )

    notice_parts = [
        "Marks are calculated only from multiple-choice questions with a stored "
        "answer key."
    ]
    if not mcq_total:
        notice_parts.append(
            "This practice set had no multiple-choice questions, so no marks were "
            "awarded automatically."
        )
    if textual_attempted:
        notice_parts.append(
            f"{textual_attempted} written answer(s) were saved but are not scored "
            "automatically; review them yourself."
        )
    if unscored_mcq:
        notice_parts.append(
            f"{unscored_mcq} multiple-choice question(s) had no stored answer key "
            "and were left unscored."
        )
    if missing_marks:
        notice_parts.append(
            f"{missing_marks} question(s) carry no marks, so they add nothing to the "
            "marks total."
        )

    def ordered(rows: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        return sorted(
            rows.values(), key=lambda row: (-row["total"], row["label"])
        )

    return {
        "sessionId": session["id"],
        "subjectId": session["subject_id"],
        "totalQuestions": total,
        "attempted": attempted,
        "unanswered": unanswered,
        "markedForReview": marked,
        "mcqTotal": mcq_total,
        "mcqAttempted": mcq_attempted,
        "mcqCorrect": mcq_correct,
        "mcqIncorrect": mcq_incorrect,
        "scorableQuestions": scorable,
        "marksAvailable": marks_available,
        "marksObtained": round(marks_obtained, 2),
        "topicBreakdown": ordered(topics),
        "difficultyBreakdown": ordered(difficulties),
        "revision": revision,
        "notice": " ".join(notice_parts),
    }


def submit_session(session_id: str) -> dict[str, Any]:
    session = question_model.session_row(session_id)
    if not session:
        raise NotFound("That practice session no longer exists. Refresh the page.")
    if not question_model.session_question_rows(session_id):
        raise ValidationError(
            "This practice session has no questions to submit. Start it from a saved "
            "practice set."
        )
    stored = question_model.result_row(session_id)
    if session["status"] == "submitted" and stored:
        return question_model.results_payload(stored)
    results = evaluate_session(session)
    row = question_model.save_results(session=session, results=results)
    return question_model.results_payload(row)


def results(session_id: str) -> dict[str, Any]:
    session = question_model.session_row(session_id)
    if not session:
        raise NotFound("That practice session no longer exists. Refresh the page.")
    stored = question_model.result_row(session_id)
    if not stored or session["status"] != "submitted":
        raise NotSubmitted(
            "Submit this practice session before opening its results."
        )
    payload = question_model.results_payload(stored)
    assert payload is not None
    return payload
