"""Question bank, practice sets, sessions, answers and results (Phase 4.3).

The bank keeps three clearly separated sources: extracted previous year questions
(``pyq``), AI-generated practice (``ai_generated``) and questions the student
wrote by hand (``manual``). An AI question is never stored as a PYQ record: PYQ
rows live in the Phase 4.2 tables and are only referenced.

Practice sessions copy the wording they practise, so a submitted session keeps its
questions and results even when the bank entry that started it is later deleted.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Iterable

from database.db import execute, query_all, query_one, transaction
from models import pyq as pyq_model
from models.subject import new_id, now_iso

QUESTION_TYPES = (
    "short_answer",
    "descriptive",
    "application",
    "scenario",
    "problem_solving",
    "multiple_choice",
)
SOURCE_KINDS = ("pyq", "ai_generated", "manual")
DIFFICULTIES = ("easy", "medium", "hard")
REVIEW_STATUSES = ("pending", "approved", "rejected")
SESSION_STATUSES = ("in_progress", "submitted")
DEFAULT_LIST_LIMIT = 500
MAX_QUESTIONS = 2000
MAX_SET_QUESTIONS = 200

_QUESTION_SELECT = """
    SELECT q.*, s.name AS subject_name, p.original_name AS paper_name
      FROM question_bank q
      JOIN subjects s ON s.id = q.subject_id
      LEFT JOIN pyq_papers p ON p.id = q.source_paper_id
"""

_SET_ITEMS_SELECT = """
    SELECT sq.position, q.*, p.original_name AS paper_name
      FROM practice_set_questions sq
      JOIN question_bank q ON q.id = sq.question_id
      LEFT JOIN pyq_papers p ON p.id = q.source_paper_id
     WHERE sq.set_id = ?
     ORDER BY sq.position
"""

_SESSION_SELECT = """
    SELECT s.*, sub.name AS subject_name
      FROM practice_sessions s
      JOIN subjects sub ON sub.id = s.subject_id
"""


def _json_list(raw: Any) -> list[Any]:
    if isinstance(raw, list):
        return raw
    try:
        value = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return value if isinstance(value, list) else []


def _json_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _like(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


# --------------------------------------------------------------------------- #
# Question bank
# --------------------------------------------------------------------------- #

def get_question(question_id: str) -> dict[str, Any] | None:
    return query_one(f"{_QUESTION_SELECT} WHERE q.id = ?", (question_id,))


def question_by_source(pyq_question_id: str) -> dict[str, Any] | None:
    return query_one(
        f"{_QUESTION_SELECT} WHERE q.source_pyq_question_id = ?", (pyq_question_id,)
    )


def list_questions(
    *,
    subject_id: str = "",
    unit_id: str = "",
    topic_id: str = "",
    marks: int | None = None,
    difficulty: str = "",
    source: str = "",
    review: str = "",
    query: str = "",
    limit: int = DEFAULT_LIST_LIMIT,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if subject_id:
        clauses.append("q.subject_id = ?")
        params.append(subject_id)
    if unit_id:
        clauses.append("q.unit_id = ?")
        params.append(unit_id)
    if topic_id:
        clauses.append("q.topic_id = ?")
        params.append(topic_id)
    if marks is not None:
        clauses.append("q.marks = ?")
        params.append(int(marks))
    if difficulty:
        clauses.append("q.difficulty = ?")
        params.append(difficulty)
    if source:
        clauses.append("q.source = ?")
        params.append(source)
    if review:
        clauses.append("q.review_status = ?")
        params.append(review)
    term = (query or "").strip()[:200]
    if term:
        clauses.append(
            "(q.text LIKE ? ESCAPE '\\' OR q.topic_name LIKE ? ESCAPE '\\')"
        )
        params.extend((_like(term), _like(term)))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(limit, MAX_QUESTIONS)))
    return query_all(
        f"{_QUESTION_SELECT}{where} ORDER BY q.created_at DESC, q.id LIMIT ?",
        tuple(params),
    )


def list_candidates(
    *,
    subject_id: str,
    unit_ids: Iterable[str] = (),
    topic_ids: Iterable[str] = (),
    marks: Iterable[int] = (),
    difficulties: Iterable[str] = (),
    sources: Iterable[str] = (),
    limit: int = MAX_QUESTIONS,
) -> list[dict[str, Any]]:
    """Questions a practice set may draw from, filtered before they are used."""
    clauses = ["q.subject_id = ?"]
    params: list[Any] = [subject_id]
    for column, values in (
        ("q.unit_id", list(unit_ids)),
        ("q.topic_id", list(topic_ids)),
        ("q.marks", [int(value) for value in marks]),
        ("q.difficulty", list(difficulties)),
        ("q.source", list(sources)),
    ):
        if values:
            clauses.append(f"{column} IN ({','.join('?' for _ in values)})")
            params.extend(values)
    params.append(max(1, min(limit, MAX_QUESTIONS)))
    return query_all(
        f"{_QUESTION_SELECT} WHERE {' AND '.join(clauses)}"
        " ORDER BY q.created_at DESC, q.id LIMIT ?",
        tuple(params),
    )


def _insert_question(connection: sqlite3.Connection, row: dict[str, Any]) -> str:
    timestamp = now_iso()
    question_id = new_id("qb")
    connection.execute(
        """
        INSERT INTO question_bank (
            id, subject_id, unit_id, topic_id, unit_number, unit_title,
            topic_name, subtopic_name, text, marks, difficulty, question_type,
            source, source_pyq_question_id, source_paper_id, source_year,
            explanation, answer_reference, options, correct_option,
            review_status, fingerprint, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            question_id,
            row["subject_id"],
            row.get("unit_id") or None,
            row.get("topic_id") or None,
            row.get("unit_number"),
            str(row.get("unit_title") or "")[:180],
            str(row.get("topic_name") or "")[:240],
            str(row.get("subtopic_name") or "")[:240],
            str(row.get("text") or ""),
            row.get("marks"),
            row.get("difficulty") if row.get("difficulty") in DIFFICULTIES else "medium",
            (
                row.get("question_type")
                if row.get("question_type") in QUESTION_TYPES
                else "short_answer"
            ),
            row.get("source") if row.get("source") in SOURCE_KINDS else "manual",
            row.get("source_pyq_question_id") or None,
            row.get("source_paper_id") or None,
            row.get("source_year"),
            str(row.get("explanation") or "")[:2000],
            str(row.get("answer_reference") or "")[:4000],
            json.dumps(list(row.get("options") or [])[:8]),
            str(row.get("correct_option") or "")[:2],
            (
                row.get("review_status")
                if row.get("review_status") in REVIEW_STATUSES
                else "approved"
            ),
            str(row.get("fingerprint") or "")[:64],
            timestamp,
            timestamp,
        ),
    )
    return question_id


def create_question(**fields: Any) -> dict[str, Any]:
    with transaction() as connection:
        question_id = _insert_question(connection, fields)
    row = get_question(question_id)
    if not row:
        raise RuntimeError("The question was written but could not be read back.")
    return row


def create_questions(*, subject_id: str, rows: Iterable[dict[str, Any]]) -> list[str]:
    prepared = [{**row, "subject_id": subject_id} for row in rows]
    if not prepared:
        return []
    with transaction() as connection:
        return [_insert_question(connection, row) for row in prepared]


def update_question(question_id: str, **fields: Any) -> dict[str, Any] | None:
    allowed = {
        "unit_id",
        "topic_id",
        "unit_number",
        "unit_title",
        "topic_name",
        "subtopic_name",
        "text",
        "marks",
        "difficulty",
        "question_type",
        "explanation",
        "answer_reference",
        "options",
        "correct_option",
        "review_status",
    }
    updates = {key: value for key, value in fields.items() if key in allowed}
    if not updates:
        return get_question(question_id)
    for key in ("unit_id", "topic_id"):
        if key in updates:
            updates[key] = updates[key] or None
    if "options" in updates:
        updates["options"] = json.dumps(list(updates["options"] or [])[:8])
    updates["updated_at"] = now_iso()
    assignments = ", ".join(f"{key} = ?" for key in updates)
    execute(
        f"UPDATE question_bank SET {assignments} WHERE id = ?",
        (*updates.values(), question_id),
    )
    return get_question(question_id)


def delete_question(question_id: str) -> dict[str, Any] | None:
    row = get_question(question_id)
    if not row:
        return None
    execute("DELETE FROM question_bank WHERE id = ?", (question_id,))
    return row


def import_pyq_question(pyq_question_id: str) -> dict[str, Any] | None:
    """Reference a Phase 4.2 question once. The PYQ record itself is not copied."""
    existing = question_by_source(pyq_question_id)
    if existing:
        return existing
    pyq = pyq_model.get_question(pyq_question_id)
    if not pyq:
        return None
    try:
        return create_question(
            subject_id=pyq["subject_id"],
            unit_id=pyq["unit_id"],
            topic_id=pyq["topic_id"],
            unit_number=pyq["unit_number"],
            unit_title=pyq["unit_title"],
            topic_name=pyq["topic_name"],
            subtopic_name="",
            text=pyq["text"],
            marks=pyq["marks"],
            difficulty="medium",
            question_type="descriptive",
            source="pyq",
            source_pyq_question_id=pyq["id"],
            source_paper_id=pyq["paper_id"],
            source_year=pyq["exam_year"],
            explanation="",
            answer_reference="",
            options=[],
            correct_option="",
            review_status="approved",
            fingerprint="",
        )
    except sqlite3.IntegrityError:
        # Two requests imported the same PYQ at once: the first one won.
        return question_by_source(pyq_question_id)


def question_payload(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    return {
        "id": row["id"],
        "subjectId": row["subject_id"],
        "subjectName": row["subject_name"],
        "unitId": row["unit_id"],
        "unitNumber": row["unit_number"],
        "unitTitle": row["unit_title"],
        "topicId": row["topic_id"],
        "topicName": row["topic_name"],
        "subtopicName": row["subtopic_name"],
        "text": row["text"],
        "marks": row["marks"],
        "difficulty": row["difficulty"],
        "questionType": row["question_type"],
        "source": row["source"],
        "sourcePyqQuestionId": row["source_pyq_question_id"],
        "sourcePaperId": row["source_paper_id"],
        "paperName": row["paper_name"],
        "sourceYear": row["source_year"],
        "explanation": row["explanation"],
        "answerReference": row["answer_reference"],
        "options": _json_list(row["options"]),
        "correctOption": row["correct_option"],
        "reviewStatus": row["review_status"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


# --------------------------------------------------------------------------- #
# Practice sets
# --------------------------------------------------------------------------- #

def get_set(set_id: str) -> dict[str, Any] | None:
    return query_one("SELECT * FROM practice_sets WHERE id = ?", (set_id,))


def list_sets(subject_id: str = "", limit: int = DEFAULT_LIST_LIMIT) -> list[dict[str, Any]]:
    if subject_id:
        return query_all(
            "SELECT * FROM practice_sets WHERE subject_id = ?"
            " ORDER BY created_at DESC, id LIMIT ?",
            (subject_id, max(1, min(limit, DEFAULT_LIST_LIMIT))),
        )
    return query_all(
        "SELECT * FROM practice_sets ORDER BY created_at DESC, id LIMIT ?",
        (max(1, min(limit, DEFAULT_LIST_LIMIT)),),
    )


def set_items(set_id: str) -> list[dict[str, Any]]:
    return query_all(_SET_ITEMS_SELECT, (set_id,))


def create_set(
    *,
    subject_id: str,
    title: str,
    config: dict[str, Any],
    question_ids: Iterable[str],
) -> dict[str, Any]:
    set_id = new_id("pset")
    ids = list(dict.fromkeys(question_ids))
    timestamp = now_iso()
    with transaction() as connection:
        connection.execute(
            """
            INSERT INTO practice_sets (
                id, subject_id, title, config, question_count, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                set_id,
                subject_id,
                title[:180],
                json.dumps(config or {}),
                len(ids),
                timestamp,
                timestamp,
            ),
        )
        for position, question_id in enumerate(ids):
            connection.execute(
                "INSERT INTO practice_set_questions (set_id, question_id, position)"
                " VALUES (?, ?, ?)",
                (set_id, question_id, position),
            )
    row = get_set(set_id)
    assert row is not None
    return row


def update_set(
    set_id: str,
    *,
    title: str | None = None,
    config: dict[str, Any] | None = None,
    question_ids: Iterable[str] | None = None,
) -> dict[str, Any] | None:
    ids = None if question_ids is None else list(dict.fromkeys(question_ids))
    timestamp = now_iso()
    with transaction() as connection:
        if title is not None:
            connection.execute(
                "UPDATE practice_sets SET title = ?, updated_at = ? WHERE id = ?",
                (title[:180], timestamp, set_id),
            )
        if config is not None:
            connection.execute(
                "UPDATE practice_sets SET config = ?, updated_at = ? WHERE id = ?",
                (json.dumps(config), timestamp, set_id),
            )
        if ids is not None:
            connection.execute(
                "DELETE FROM practice_set_questions WHERE set_id = ?", (set_id,)
            )
            for position, question_id in enumerate(ids):
                connection.execute(
                    "INSERT INTO practice_set_questions (set_id, question_id, position)"
                    " VALUES (?, ?, ?)",
                    (set_id, question_id, position),
                )
            connection.execute(
                "UPDATE practice_sets SET question_count = ?, updated_at = ? WHERE id = ?",
                (len(ids), timestamp, set_id),
            )
        elif title is None and config is None:
            connection.execute(
                "UPDATE practice_sets SET updated_at = ? WHERE id = ?", (timestamp, set_id)
            )
    return get_set(set_id)


def delete_set(set_id: str) -> dict[str, Any] | None:
    row = get_set(set_id)
    if not row:
        return None
    execute("DELETE FROM practice_sets WHERE id = ?", (set_id,))
    return row


def set_payload(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    items = set_items(row["id"])
    return {
        "id": row["id"],
        "subjectId": row["subject_id"],
        "title": row["title"],
        "config": _json_dict(row["config"]),
        "questionCount": len(items),
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "items": [
            {
                "questionId": item["id"],
                "position": item["position"],
                "text": item["text"],
                "marks": item["marks"],
                "difficulty": item["difficulty"],
                "questionType": item["question_type"],
                "source": item["source"],
                "topicName": item["topic_name"],
                "unitTitle": item["unit_title"],
                "sourceYear": item["source_year"],
                "reviewStatus": item["review_status"],
            }
            for item in items
        ],
    }


# --------------------------------------------------------------------------- #
# Practice sessions
# --------------------------------------------------------------------------- #

def session_row(session_id: str) -> dict[str, Any] | None:
    return query_one(f"{_SESSION_SELECT} WHERE s.id = ?", (session_id,))


def list_session_rows(subject_id: str, limit: int = DEFAULT_LIST_LIMIT) -> list[dict[str, Any]]:
    return query_all(
        f"{_SESSION_SELECT} WHERE s.subject_id = ? ORDER BY s.started_at DESC, s.id LIMIT ?",
        (subject_id, max(1, min(limit, DEFAULT_LIST_LIMIT))),
    )


def session_question_rows(session_id: str) -> list[dict[str, Any]]:
    return query_all(
        "SELECT * FROM practice_session_questions WHERE session_id = ?"
        " ORDER BY position, rowid",
        (session_id,),
    )


def session_answer_rows(session_id: str) -> list[dict[str, Any]]:
    return query_all(
        "SELECT * FROM practice_answers WHERE session_id = ? ORDER BY created_at, rowid",
        (session_id,),
    )


def session_question(session_id: str, item_id: str) -> dict[str, Any] | None:
    return query_one(
        "SELECT * FROM practice_session_questions WHERE id = ? AND session_id = ?",
        (item_id, session_id),
    )


def create_session(
    *,
    set_row: dict[str, Any],
    questions: Iterable[dict[str, Any]],
    title: str,
) -> dict[str, Any]:
    session_id = new_id("pracsess")
    timestamp = now_iso()
    prepared = list(questions)
    with transaction() as connection:
        connection.execute(
            """
            INSERT INTO practice_sessions (
                id, set_id, subject_id, title, status, started_at, submitted_at, updated_at
            ) VALUES (?, ?, ?, ?, 'in_progress', ?, NULL, ?)
            """,
            (
                session_id,
                set_row["id"],
                set_row["subject_id"],
                title[:180],
                timestamp,
                timestamp,
            ),
        )
        for position, question in enumerate(prepared):
            connection.execute(
                """
                INSERT INTO practice_session_questions (
                    id, session_id, question_id, position, source, number, text, marks,
                    difficulty, question_type, topic_id, topic_name, unit_title,
                    answer_reference, options, correct_option, source_year
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id("pracq"),
                    session_id,
                    question.get("id"),
                    position,
                    question.get("source") if question.get("source") in SOURCE_KINDS else "manual",
                    str(position + 1),
                    question.get("text") or "",
                    question.get("marks"),
                    (
                        question.get("difficulty")
                        if question.get("difficulty") in DIFFICULTIES
                        else "medium"
                    ),
                    (
                        question.get("question_type")
                        if question.get("question_type") in QUESTION_TYPES
                        else "short_answer"
                    ),
                    question.get("topic_id") or None,
                    question.get("topic_name") or "",
                    question.get("unit_title") or "",
                    question.get("answer_reference") or "",
                    json.dumps(_json_list(question.get("options"))[:8]),
                    question.get("correct_option") or "",
                    question.get("source_year"),
                ),
            )
    row = session_row(session_id)
    assert row is not None
    return row


def save_answer(
    *,
    session_id: str,
    item_id: str,
    answer: str,
    selected_option: str,
    marked_for_review: bool,
) -> dict[str, Any]:
    timestamp = now_iso()
    existing = query_one(
        "SELECT id FROM practice_answers WHERE session_question_id = ?", (item_id,)
    )
    if existing:
        execute(
            """
            UPDATE practice_answers
               SET answer = ?, selected_option = ?, marked_for_review = ?, updated_at = ?
             WHERE id = ?
            """,
            (
                answer[:4000],
                selected_option[:8],
                1 if marked_for_review else 0,
                timestamp,
                existing["id"],
            ),
        )
        answer_id = existing["id"]
    else:
        answer_id = new_id("pracans")
        execute(
            """
            INSERT INTO practice_answers (
                id, session_id, session_question_id, answer, selected_option,
                marked_for_review, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                answer_id,
                session_id,
                item_id,
                answer[:4000],
                selected_option[:8],
                1 if marked_for_review else 0,
                timestamp,
                timestamp,
            ),
        )
    execute(
        "UPDATE practice_sessions SET updated_at = ? WHERE id = ?", (timestamp, session_id)
    )
    row = query_one("SELECT * FROM practice_answers WHERE id = ?", (answer_id,))
    assert row is not None
    return row


def mark_submitted(session_id: str) -> None:
    timestamp = now_iso()
    execute(
        "UPDATE practice_sessions SET status = 'submitted', submitted_at = ?, updated_at = ?"
        " WHERE id = ? AND status = 'in_progress'",
        (timestamp, timestamp, session_id),
    )


def save_results(
    *, session: dict[str, Any], results: dict[str, Any]
) -> dict[str, Any]:
    result_id = new_id("pracres")
    timestamp = now_iso()
    with transaction() as connection:
        connection.execute("DELETE FROM practice_results WHERE session_id = ?", (session["id"],))
        connection.execute(
            """
            INSERT INTO practice_results (
                id, session_id, subject_id, total_questions, attempted, unanswered,
                marked_for_review, mcq_total, mcq_attempted, mcq_correct,
                mcq_incorrect, scorable_questions, marks_available, marks_obtained,
                breakdown, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                result_id,
                session["id"],
                session["subject_id"],
                int(results["totalQuestions"]),
                int(results["attempted"]),
                int(results["unanswered"]),
                int(results["markedForReview"]),
                int(results["mcqTotal"]),
                int(results["mcqAttempted"]),
                int(results["mcqCorrect"]),
                int(results["mcqIncorrect"]),
                int(results["scorableQuestions"]),
                int(results["marksAvailable"]),
                float(results["marksObtained"]),
                json.dumps(
                    {
                        "topicBreakdown": results.get("topicBreakdown") or [],
                        "difficultyBreakdown": results.get("difficultyBreakdown") or [],
                        "revision": results.get("revision") or [],
                        "notice": results.get("notice") or "",
                    }
                ),
                timestamp,
            ),
        )
        connection.execute(
            "UPDATE practice_sessions SET status = 'submitted', submitted_at = ?,"
            " updated_at = ? WHERE id = ?",
            (timestamp, timestamp, session["id"]),
        )
    row = query_one("SELECT * FROM practice_results WHERE id = ?", (result_id,))
    assert row is not None
    return row


def result_row(session_id: str) -> dict[str, Any] | None:
    return query_one("SELECT * FROM practice_results WHERE session_id = ?", (session_id,))


def results_payload(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    breakdown = _json_dict(row["breakdown"])
    return {
        "id": row["id"],
        "sessionId": row["session_id"],
        "subjectId": row["subject_id"],
        "totalQuestions": row["total_questions"],
        "attempted": row["attempted"],
        "unanswered": row["unanswered"],
        "markedForReview": row["marked_for_review"],
        "mcqTotal": row["mcq_total"],
        "mcqAttempted": row["mcq_attempted"],
        "mcqCorrect": row["mcq_correct"],
        "mcqIncorrect": row["mcq_incorrect"],
        "scorableQuestions": row["scorable_questions"],
        "marksAvailable": row["marks_available"],
        "marksObtained": round(float(row["marks_obtained"] or 0), 2),
        "topicBreakdown": breakdown.get("topicBreakdown") or [],
        "difficultyBreakdown": breakdown.get("difficultyBreakdown") or [],
        "revision": breakdown.get("revision") or [],
        "notice": breakdown.get("notice") or "",
        "createdAt": row["created_at"],
    }


# --------------------------------------------------------------------------- #
# Combined session payload
# --------------------------------------------------------------------------- #

def _answered(answer: dict[str, Any] | None) -> bool:
    if not answer:
        return False
    return bool(
        (answer["answer"] or "").strip() or (answer["selected_option"] or "").strip()
    )


def answer_payload(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    return {
        "itemId": row["session_question_id"],
        "answer": row["answer"],
        "selectedOption": row["selected_option"],
        "markedForReview": bool(row["marked_for_review"]),
        "updatedAt": row["updated_at"],
    }


def session_payload(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    questions = session_question_rows(row["id"])
    answers = session_answer_rows(row["id"])
    by_item = {answer["session_question_id"]: answer for answer in answers}
    return {
        "session": {
            "id": row["id"],
            "setId": row["set_id"],
            "subjectId": row["subject_id"],
            "subjectName": row["subject_name"],
            "title": row["title"],
            "status": row["status"],
            "startedAt": row["started_at"],
            "submittedAt": row["submitted_at"],
            "updatedAt": row["updated_at"],
            "questionCount": len(questions),
            "answeredCount": sum(
                1 for item in questions if _answered(by_item.get(item["id"]))
            ),
        },
        "questions": [
            {
                "id": item["id"],
                "questionId": item["question_id"],
                "position": item["position"],
                "number": item["number"],
                "text": item["text"],
                "marks": item["marks"],
                "difficulty": item["difficulty"],
                "questionType": item["question_type"],
                "source": item["source"],
                "topicName": item["topic_name"],
                "unitTitle": item["unit_title"],
                "sourceYear": item["source_year"],
                "options": _json_list(item["options"]),
            }
            for item in questions
        ],
        "answers": [
            answer_payload(by_item[item["id"]])
            for item in questions
            if item["id"] in by_item
        ],
    }
