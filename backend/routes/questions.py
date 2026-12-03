"""Question Intelligence endpoints: bank, generation, practice sets and sessions."""

from __future__ import annotations

from typing import Any

from flask import Blueprint, g, jsonify, request

from config import (
    PRACTICE_MAX_QUESTIONS,
    QB_MAX_GENERATE,
    QB_MAX_QUESTION_CHARS,
    QB_MIN_QUESTION_CHARS,
)
from database.db import query_all, query_one
from errors import DuplicateQuestion, NotFound, ValidationError
from models import question as question_model
from models import subject as subject_model
from services import question_intelligence_service

bp = Blueprint("questions", __name__, url_prefix="/api")

MANUAL_SOURCES = ("manual", "ai_generated")


def _body() -> dict[str, Any]:
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _text(value: Any, limit: int = 200) -> str:
    collapsed = " ".join(str(value or "").split())
    return collapsed[:limit].strip()


def _required(value: Any, label: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValidationError(f"Choose {label} first.")
    return text


def _marks(value: Any, *, label: str, allow_empty: bool) -> int | None:
    if value is None or str(value).strip() == "":
        if allow_empty:
            return None
        raise ValidationError(f"Choose {label} first.")
    if isinstance(value, bool):
        raise ValidationError(f"{label.capitalize()} must be a whole number.")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValidationError(
            f"{label.capitalize()} must be a whole number, for example 8."
        ) from None
    if not 1 <= number <= 100:
        raise ValidationError(f"{label.capitalize()} must be between 1 and 100.")
    return number


def _count(value: Any, label: str, maximum: int) -> int:
    if value is None or str(value).strip() == "":
        raise ValidationError(f"Choose {label} first.")
    if isinstance(value, bool):
        raise ValidationError(f"{label.capitalize()} must be a whole number.")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{label.capitalize()} must be a whole number.") from None
    if not 1 <= number <= maximum:
        raise ValidationError(
            f"{label.capitalize()} must be between 1 and {maximum}."
        )
    return number


def _choice(value: Any, allowed: tuple[str, ...], label: str, default: str = "") -> str:
    text = str(value or "").strip().lower()
    if not text:
        if default:
            return default
        raise ValidationError(f"Choose {label} first.")
    if text not in allowed:
        raise ValidationError(f"{label.capitalize()} must be one of: {', '.join(allowed)}.")
    return text


def _bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _require_subject(subject_id: str) -> dict[str, Any]:
    user_id = getattr(g, "current_user", {}).get("id") if hasattr(g, "current_user") else None
    if user_id:
        subject = subject_model.get_subject_for_user(subject_id, user_id)
    else:
        subject = subject_model.get_subject(subject_id)
    if not subject:
        raise NotFound(
            "That subject no longer exists. Refresh the page and choose a subject again."
        )
    return subject


def _unit(subject_id: str, value: Any) -> dict[str, Any] | None:
    unit_id = str(value or "").strip()
    if not unit_id:
        return None
    unit = query_one(
        "SELECT id, unit_number, title FROM units WHERE id = ? AND subject_id = ?",
        (unit_id, subject_id),
    )
    if not unit:
        raise ValidationError("That unit is not part of this subject.")
    return unit


def _topic(subject_id: str, value: Any) -> dict[str, Any] | None:
    topic_id = str(value or "").strip()
    if not topic_id:
        return None
    topic = query_one(
        """
        SELECT t.id, t.name, u.id AS unit_id, u.unit_number, u.title AS unit_title
          FROM topics t
          JOIN units u ON u.id = t.unit_id
         WHERE t.id = ? AND u.subject_id = ?
        """,
        (topic_id, subject_id),
    )
    if not topic:
        raise ValidationError("That topic is not part of this subject's syllabus.")
    return topic


def _require_question(question_id: str) -> dict[str, Any]:
    row = question_model.get_question(question_id)
    if not row:
        raise NotFound("That question no longer exists. Refresh the question bank.")
    user_id = getattr(g, "current_user", {}).get("id") if hasattr(g, "current_user") else None
    if user_id and not subject_model.get_subject_for_user(row["subject_id"], user_id):
        raise NotFound("That question no longer exists. Refresh the question bank.")
    return row


def _require_set(set_id: str) -> dict[str, Any]:
    row = question_model.get_set(set_id)
    if not row:
        raise NotFound("That practice set no longer exists. Refresh the list.")
    user_id = getattr(g, "current_user", {}).get("id") if hasattr(g, "current_user") else None
    if user_id and not subject_model.get_subject_for_user(row["subject_id"], user_id):
        raise NotFound("That practice set no longer exists. Refresh the list.")
    return row


def _require_session(session_id: str) -> dict[str, Any]:
    row = question_model.session_row(session_id)
    if not row:
        raise NotFound("That practice session no longer exists. Refresh the page.")
    user_id = getattr(g, "current_user", {}).get("id") if hasattr(g, "current_user") else None
    if user_id and not subject_model.get_subject_for_user(row["subject_id"], user_id):
        raise NotFound("That practice session no longer exists. Refresh the page.")
    return row


def _options(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValidationError("The choices must be sent as a list of options.")
    options: list[str] = []
    for raw in value[:6]:
        text = _text(raw, 200)
        if text and text not in options:
            options.append(text)
    return options


def _correct_option(value: Any, options: list[str]) -> str:
    text = str(value or "").strip().upper()[:1]
    if not text:
        return ""
    accepted = "ABCDEF"[: len(options)]
    if text not in accepted:
        raise ValidationError(
            "The answer option must be a letter inside the question's choices."
        )
    return text


def _config(raw: Any) -> dict[str, Any]:
    body = raw if isinstance(raw, dict) else {}

    def strings(key: str, limit: int) -> list[str]:
        value = body.get(key)
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValidationError(f"The {key} selection must be a list.")
        return [str(item).strip()[:80] for item in value[:limit] if str(item).strip()]

    count = body.get("count")
    try:
        wanted = max(1, min(int(count), PRACTICE_MAX_QUESTIONS))
    except (TypeError, ValueError):
        wanted = 10
    marks: list[int] = []
    raw_marks = body.get("marks")
    for item in raw_marks if isinstance(raw_marks, list) else []:
        try:
            value = int(item)
        except (TypeError, ValueError):
            continue
        if 1 <= value <= 100 and value not in marks:
            marks.append(value)
    difficulties = [
        str(item).strip().lower()
        for item in body.get("difficulties") or []
        if str(item).strip().lower() in question_model.DIFFICULTIES
    ]
    return {
        "unitIds": strings("unitIds", 40),
        "topicIds": strings("topicIds", 200),
        "marks": marks,
        "difficulties": difficulties,
        "count": wanted,
        "includePyq": _bool(body.get("includePyq"), True),
        "includeGenerated": _bool(body.get("includeGenerated"), True),
        "includeManual": _bool(body.get("includeManual"), True),
        "query": _text(body.get("query"), 120),
    }


def _question_ids(
    subject_id: str, bank_ids: Any, pyq_ids: Any
) -> list[dict[str, Any]]:
    """Validate bank ids and reference PYQ records once, without copying them."""
    if bank_ids is None:
        bank_ids = []
    if not isinstance(bank_ids, list):
        raise ValidationError("The question selection must be a list.")
    if pyq_ids is None:
        pyq_ids = []
    if not isinstance(pyq_ids, list):
        raise ValidationError("The previous year question selection must be a list.")

    ids: list[str] = [str(item).strip() for item in bank_ids if str(item).strip()]
    for raw in pyq_ids[:PRACTICE_MAX_QUESTIONS]:
        pyq_id = str(raw).strip()
        if not pyq_id:
            continue
        row = question_model.import_pyq_question(pyq_id)
        if not row:
            raise ValidationError(
                "One of those previous year questions no longer exists. Refresh the "
                "PYQ library and add it again."
            )
        ids.append(row["id"])

    ordered: list[str] = list(dict.fromkeys(ids))
    if not ordered:
        raise ValidationError(
            "Add at least one question to the practice set."
        )
    if len(ordered) > PRACTICE_MAX_QUESTIONS:
        raise ValidationError(
            f"A practice set can hold at most {PRACTICE_MAX_QUESTIONS} questions."
        )
    found: dict[str, dict[str, Any]] = {}
    placeholders = ",".join("?" for _ in ordered)
    for row in query_all(
        f"SELECT * FROM question_bank WHERE id IN ({placeholders})", tuple(ordered)
    ):
        found[row["id"]] = row
    for question_id in ordered:
        row = found.get(question_id)
        if not row:
            raise ValidationError(
                "One of those questions no longer exists. Refresh the question bank."
            )
        if row["subject_id"] != subject_id:
            raise ValidationError(
                "Every question in a practice set must belong to the same subject."
            )
        if row["review_status"] == "rejected":
            raise ValidationError(
                "A discarded question cannot be added to a practice set. Restore it "
                "in the question bank first."
            )
    return [found[question_id] for question_id in ordered]


# --------------------------------------------------------------------------- #
# Question bank
# --------------------------------------------------------------------------- #

@bp.get("/questions/pyq-evidence")
def pyq_evidence():
    subject_id = (request.args.get("subjectId") or "").strip()
    _require_subject(subject_id)
    unit_id = (request.args.get("unitId") or "").strip()
    if unit_id:
        _unit(subject_id, unit_id)
    topic_id = (request.args.get("topicId") or "").strip()
    if topic_id:
        _topic(subject_id, topic_id)
    return jsonify(
        question_intelligence_service.pyq_evidence(
            subject_id, unit_id=unit_id, topic_id=topic_id
        )
    )


@bp.get("/questions")
def list_questions():
    subject_id = (request.args.get("subjectId") or "").strip()
    if not subject_id:
        raise ValidationError(
            "Choose a subject before browsing the question bank, so the list stays focused."
        )
    _require_subject(subject_id)

    unit_id = (request.args.get("unitId") or "").strip()
    if unit_id:
        _unit(subject_id, unit_id)
    topic_id = (request.args.get("topicId") or "").strip()
    if topic_id:
        _topic(subject_id, topic_id)

    marks_raw = (request.args.get("marks") or "").strip()
    marks = None
    if marks_raw:
        marks = _marks(marks_raw, label="marks", allow_empty=False)

    difficulty = (request.args.get("difficulty") or "").strip().lower()
    if difficulty and difficulty not in question_model.DIFFICULTIES:
        raise ValidationError(
            "The difficulty filter must be easy, medium or hard."
        )
    source = (request.args.get("source") or "").strip().lower()
    if source and source not in question_model.SOURCE_KINDS:
        raise ValidationError(
            "The source filter must be pyq, ai_generated or manual."
        )
    review = (request.args.get("review") or "").strip().lower()
    if review and review not in question_model.REVIEW_STATUSES:
        raise ValidationError(
            "The review filter must be pending, approved or rejected."
        )

    rows = question_model.list_questions(
        subject_id=subject_id,
        unit_id=unit_id,
        topic_id=topic_id,
        marks=marks,
        difficulty=difficulty,
        source=source,
        review=review,
        query=(request.args.get("query") or "").strip()[:200],
        limit=question_model.MAX_QUESTIONS,
    )
    return jsonify({"questions": [question_model.question_payload(row) for row in rows]})


@bp.post("/questions/generate")
def generate_questions():
    body = _body()
    subject_id = _required(body.get("subjectId"), "a subject")
    subject = _require_subject(subject_id)

    topic_id = str(body.get("topicId") or "").strip()
    if topic_id:
        _topic(subject_id, topic_id)
    unit_id = str(body.get("unitId") or "").strip()
    if unit_id and not topic_id:
        _unit(subject_id, unit_id)

    marks = _marks(body.get("marks", 8), label="marks", allow_empty=False)
    assert marks is not None
    difficulty = _choice(
        body.get("difficulty"),
        question_model.DIFFICULTIES,
        "the difficulty",
        "medium",
    )
    question_type = _choice(
        body.get("questionType"),
        question_model.QUESTION_TYPES,
        "the question type",
        "descriptive",
    )
    count = _count(body.get("count", 5), "how many questions", QB_MAX_GENERATE)

    return jsonify(
        question_intelligence_service.generate_questions(
            subject_id,
            unit_id=unit_id or None,
            topic_id=topic_id or None,
            marks=marks,
            difficulty=difficulty,
            count=count,
            question_type=question_type,
            include_material=_bool(body.get("includeMaterial"), True),
            include_pyq=_bool(body.get("includePyq"), True),
            save=_bool(body.get("save"), False),
        )
    )


@bp.post("/questions")
def create_question():
    body = _body()
    subject_id = _required(body.get("subjectId"), "a subject")
    _require_subject(subject_id)

    text = _text(body.get("text"), QB_MAX_QUESTION_CHARS)
    if len(text) < QB_MIN_QUESTION_CHARS:
        raise ValidationError(
            f"Write at least {QB_MIN_QUESTION_CHARS} characters of question text "
            "before saving it."
        )

    source = _choice(
        body.get("source"), MANUAL_SOURCES, "the question source", "manual"
    )
    question_type = _choice(
        body.get("questionType"),
        question_model.QUESTION_TYPES,
        "the question type",
        "short_answer",
    )
    difficulty = _choice(
        body.get("difficulty"),
        question_model.DIFFICULTIES,
        "the difficulty",
        "medium",
    )
    marks = _marks(body.get("marks"), label="marks", allow_empty=True)
    options = _options(body.get("options"))
    correct = _correct_option(body.get("correctOption"), options)
    if question_type == "multiple_choice" and len(options) < 2:
        raise ValidationError(
            "A multiple choice question needs at least two answer options."
        )

    topic = _topic(subject_id, body.get("topicId"))
    unit = _unit(subject_id, body.get("unitId"))
    if topic and unit and topic["unit_id"] != unit["id"]:
        raise ValidationError("That topic is not part of the chosen unit.")
    if topic and not unit:
        unit = {
            "id": topic["unit_id"],
            "unit_number": topic["unit_number"],
            "title": topic["unit_title"],
        }

    if source == "ai_generated" and question_intelligence_service.is_duplicate(
        subject_id, text
    ):
        raise DuplicateQuestion(
            "A question with almost the same wording is already in this subject's "
            "question bank."
        )

    row = question_model.create_question(
        subject_id=subject_id,
        unit_id=unit["id"] if unit else None,
        topic_id=topic["id"] if topic else None,
        unit_number=unit["unit_number"] if unit else None,
        unit_title=unit["title"] if unit else "",
        topic_name=topic["name"] if topic else "",
        subtopic_name=_text(body.get("subtopicName"), 240),
        text=text,
        marks=marks,
        difficulty=difficulty,
        question_type=question_type,
        source=source,
        source_pyq_question_id=None,
        source_paper_id=None,
        source_year=None,
        explanation=_text(body.get("explanation"), 2000),
        answer_reference=_text(body.get("answerReference"), 4000),
        options=options,
        correct_option=correct,
        review_status="approved" if source == "manual" else "pending",
        fingerprint="",
    )
    return jsonify(question_model.question_payload(row)), 201


@bp.get("/questions/<question_id>")
def get_question(question_id: str):
    row = _require_question(question_id)
    return jsonify(question_model.question_payload(row))


@bp.patch("/questions/<question_id>")
def update_question(question_id: str):
    row = _require_question(question_id)
    subject_id = row["subject_id"]
    body = _body()
    updates: dict[str, Any] = {}

    if "text" in body:
        text = _text(body.get("text"), QB_MAX_QUESTION_CHARS)
        if len(text) < QB_MIN_QUESTION_CHARS:
            raise ValidationError(
                f"The question text needs at least {QB_MIN_QUESTION_CHARS} characters."
            )
        updates["text"] = text

    if "marks" in body:
        updates["marks"] = _marks(body.get("marks"), label="marks", allow_empty=True)

    if "difficulty" in body:
        updates["difficulty"] = _choice(
            body.get("difficulty"), question_model.DIFFICULTIES, "the difficulty"
        )

    if "questionType" in body:
        updates["question_type"] = _choice(
            body.get("questionType"),
            question_model.QUESTION_TYPES,
            "the question type",
        )

    if "options" in body:
        updates["options"] = _options(body.get("options"))

    if "correctOption" in body:
        current = updates.get("options", row["options"])
        current_options = (
            question_model._json_list(current) if isinstance(current, str) else list(current or [])
        )
        updates["correct_option"] = _correct_option(
            body.get("correctOption"), current_options
        )

    if "reviewStatus" in body:
        updates["review_status"] = _choice(
            body.get("reviewStatus"),
            question_model.REVIEW_STATUSES,
            "the review status",
        )

    if "explanation" in body:
        updates["explanation"] = _text(body.get("explanation"), 2000)
    if "answerReference" in body:
        updates["answer_reference"] = _text(body.get("answerReference"), 4000)

    if "unitId" in body or "topicId" in body:
        topic = _topic(subject_id, body.get("topicId"))
        unit = _unit(subject_id, body.get("unitId"))
        if topic and unit and topic["unit_id"] != unit["id"]:
            raise ValidationError("That topic is not part of the chosen unit.")
        if topic:
            unit = {
                "id": topic["unit_id"],
                "unit_number": topic["unit_number"],
                "title": topic["unit_title"],
            }
        updates["unit_id"] = unit["id"] if unit else None
        updates["topic_id"] = topic["id"] if topic else None
        updates["unit_number"] = unit["unit_number"] if unit else None
        updates["unit_title"] = unit["title"] if unit else ""
        updates["topic_name"] = topic["name"] if topic else ""

    kind = updates.get("question_type", row["question_type"])
    options = updates.get("options", row["options"])
    option_list = (
        question_model._json_list(options) if isinstance(options, str) else list(options or [])
    )
    if kind == "multiple_choice" and len(option_list) < 2:
        raise ValidationError(
            "A multiple choice question needs at least two answer options."
        )
    if updates.get("correct_option") and len(updates["correct_option"]) != 1:
        raise ValidationError("The answer option must be a single letter.")

    if not updates:
        raise ValidationError(
            "Send a correction to the question text, marks, scope or review status."
        )

    updated = question_model.update_question(question_id, **updates)
    return jsonify(question_model.question_payload(updated))


@bp.delete("/questions/<question_id>")
def delete_question(question_id: str):
    _require_question(question_id)
    row = question_model.delete_question(question_id)
    if not row:
        raise NotFound("That question no longer exists. Refresh the question bank.")
    return jsonify(
        {
            "ok": True,
            "id": question_id,
            "subjectId": row["subject_id"],
            # A PYQ bank entry only referenced the Phase 4.2 record.
            "pyqPreserved": row["source"] == "pyq",
        }
    )


# --------------------------------------------------------------------------- #
# Practice sets
# --------------------------------------------------------------------------- #

@bp.post("/practice-sets")
def create_practice_set():
    body = _body()
    subject_id = _required(body.get("subjectId"), "a subject")
    subject = _require_subject(subject_id)
    questions = _question_ids(
        subject_id, body.get("questionIds"), body.get("pyqQuestionIds")
    )
    title = _text(body.get("title"), 180) or f"Practice · {subject['name']}"
    row = question_model.create_set(
        subject_id=subject_id,
        title=title,
        config=_config(body.get("config")),
        question_ids=[question["id"] for question in questions],
    )
    return jsonify(question_model.set_payload(row)), 201


@bp.get("/practice-sets")
def list_practice_sets():
    subject_id = (request.args.get("subjectId") or "").strip()
    if not subject_id:
        raise ValidationError("Choose a subject to see its saved practice sets.")
    _require_subject(subject_id)
    rows = question_model.list_sets(subject_id)
    return jsonify(
        {
            "sets": [
                question_model.set_payload(row) for row in rows if row is not None
            ]
        }
    )


@bp.get("/practice-sets/<set_id>")
def get_practice_set(set_id: str):
    row = _require_set(set_id)
    return jsonify(question_model.set_payload(row))


@bp.patch("/practice-sets/<set_id>")
def update_practice_set(set_id: str):
    row = _require_set(set_id)
    body = _body()
    title = None
    question_ids = None
    config = None

    if "title" in body:
        title = _text(body.get("title"), 180)
        if not title:
            raise ValidationError("Give the practice set a name, or leave it unchanged.")
    if "questionIds" in body or "pyqQuestionIds" in body:
        rows = _question_ids(
            row["subject_id"], body.get("questionIds"), body.get("pyqQuestionIds")
        )
        question_ids = [question["id"] for question in rows]
    if "config" in body:
        config = _config(body.get("config"))

    if title is None and question_ids is None and config is None:
        raise ValidationError("Send a name, questions or configuration to update the set.")
    updated = question_model.update_set(
        set_id, title=title, config=config, question_ids=question_ids
    )
    return jsonify(question_model.set_payload(updated))


@bp.delete("/practice-sets/<set_id>")
def delete_practice_set(set_id: str):
    _require_set(set_id)
    row = question_model.delete_set(set_id)
    if not row:
        raise NotFound("That practice set no longer exists. Refresh the list.")
    return jsonify(
        {
            "ok": True,
            "id": set_id,
            "subjectId": row["subject_id"],
            "message": (
                "The practice set and its sessions and results were deleted. The "
                "questions themselves remain in the question bank."
            ),
        }
    )


# --------------------------------------------------------------------------- #
# Practice sessions
# --------------------------------------------------------------------------- #

@bp.get("/practice-sessions")
def list_practice_sessions():
    subject_id = (request.args.get("subjectId") or "").strip()
    if not subject_id:
        raise ValidationError("Choose a subject to see its practice attempts.")
    _require_subject(subject_id)
    status = (request.args.get("status") or "").strip().lower()
    if status and status not in question_model.SESSION_STATUSES:
        raise ValidationError("The status filter must be in_progress or submitted.")
    rows = question_model.list_session_rows(subject_id)
    if status:
        rows = [row for row in rows if row["status"] == status]
    sessions = []
    for row in rows:
        payload = question_model.session_payload(row)
        assert payload is not None
        sessions.append(payload["session"])
    return jsonify({"sessions": sessions})


@bp.post("/practice-sessions")
def start_practice_session():
    body = _body()
    set_id = _required(body.get("setId"), "a practice set")
    set_row = _require_set(set_id)
    if set_row["question_count"] <= 0:
        raise ValidationError(
            "That practice set has no questions. Add questions to it before practising."
        )
    items = question_model.set_items(set_id)
    if not items:
        raise ValidationError(
            "The questions in that practice set no longer exist. Rebuild the set."
        )
    title = _text(body.get("title"), 180) or set_row["title"]
    session = question_model.create_session(
        set_row=set_row, questions=items, title=title
    )
    payload = question_model.session_payload(session)
    assert payload is not None
    return jsonify(payload), 201


@bp.get("/practice-sessions/<session_id>")
def get_practice_session(session_id: str):
    session = _require_session(session_id)
    payload = question_model.session_payload(session)
    assert payload is not None
    return jsonify(payload)


@bp.post("/practice-sessions/<session_id>/answers")
def save_practice_answer(session_id: str):
    session = _require_session(session_id)
    if session["status"] != "in_progress":
        raise ValidationError(
            "This practice session has been submitted, so its answers can no longer change."
        )
    body = _body()
    item_id = _required(body.get("itemId"), "a question")
    item = question_model.session_question(session_id, item_id)
    if not item:
        raise NotFound("That question is not part of this practice session.")

    answer = str(body.get("answer") or "")[:4000]
    selected = str(body.get("selectedOption") or "").strip().upper()[:1]
    options = question_model._json_list(item["options"])
    if selected and options:
        accepted = "ABCDEF"[: len(options)]
        if selected not in accepted:
            raise ValidationError(
                "Choose one of the answer options shown for this question."
            )
    if selected and not options:
        raise ValidationError("This question has no answer options to choose from.")

    question_model.save_answer(
        session_id=session_id,
        item_id=item_id,
        answer=answer,
        selected_option=selected,
        marked_for_review=bool(body.get("markedForReview")),
    )
    refreshed = question_model.session_row(session_id)
    assert refreshed is not None
    payload = question_model.session_payload(refreshed)
    assert payload is not None
    return jsonify(payload)


@bp.post("/practice-sessions/<session_id>/submit")
def submit_practice_session(session_id: str):
    _require_session(session_id)
    return jsonify(question_intelligence_service.submit_session(session_id))


@bp.get("/practice-sessions/<session_id>/results")
def practice_results(session_id: str):
    _require_session(session_id)
    return jsonify(question_intelligence_service.results(session_id))
