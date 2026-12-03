"""Phase 4.4 persistence for topic progress and logged study activity.

The uploaded syllabus is authoritative for the three syllabus states
(``not-started``, ``learning``, ``completed``). This module adds the one state
the syllabus does not model — *needs revision* — as an overlay on the topic, so
there is only ever one stored syllabus status.

Study minutes are only ever recorded from activity the student actually logged;
nothing here invents completion, time, mastery or practice attempts.
"""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from database.db import execute, query_all, query_one, transaction
from models.subject import new_id, now_iso

ACTIVITY_KINDS = ("study", "material", "practice", "revision", "prepare", "plan")
PROGRESS_STATUSES = ("not_started", "in_progress", "completed", "needs_revision")
DUPLICATE_KEY_RE = re.compile(r"[A-Za-z0-9:_.-]{1,120}")

# The four progress states map onto the three syllabus states.
STATUS_TO_TOPIC = {
    "not_started": "not-started",
    "in_progress": "learning",
    "completed": "completed",
    "needs_revision": "learning",
}
TOPIC_TO_STATUS = {
    "not-started": "not_started",
    "learning": "in_progress",
    "completed": "completed",
}


# --------------------------------------------------------------------------- #
# Topic progress
# --------------------------------------------------------------------------- #

def progress_rows(subject_id: str) -> dict[str, dict[str, Any]]:
    rows = query_all("SELECT * FROM topic_progress WHERE subject_id = ?", (subject_id,))
    return {row["topic_id"]: row for row in rows}


def progress_row(topic_id: str) -> dict[str, Any] | None:
    return query_one("SELECT * FROM topic_progress WHERE topic_id = ?", (topic_id,))


def _touch_studied(
    connection: sqlite3.Connection,
    *,
    subject_id: str,
    unit_id: str,
    topic_id: str,
    studied_at: str,
) -> None:
    """Record the last study moment without clearing the revision overlay."""
    connection.execute(
        """
        INSERT INTO topic_progress (
            id, subject_id, unit_id, topic_id, needs_revision, last_studied_at,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, 0, ?, ?, ?)
        ON CONFLICT(topic_id) DO UPDATE SET
            last_studied_at = excluded.last_studied_at,
            updated_at = excluded.updated_at
        """,
        (new_id("tprog"), subject_id, unit_id, topic_id, studied_at, studied_at, studied_at),
    )


def set_status(subject_id: str, unit_id: str, topic_id: str, status: str) -> None:
    """Write the progress state once: syllabus status plus revision overlay."""
    timestamp = now_iso()
    with transaction() as connection:
        connection.execute(
            "UPDATE topics SET status = ? WHERE id = ?",
            (STATUS_TO_TOPIC[status], topic_id),
        )
        connection.execute(
            """
            INSERT INTO topic_progress (
                id, subject_id, unit_id, topic_id, needs_revision, last_studied_at,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, NULL, ?, ?)
            ON CONFLICT(topic_id) DO UPDATE SET
                needs_revision = excluded.needs_revision,
                updated_at = excluded.updated_at
            """,
            (
                new_id("tprog"),
                subject_id,
                unit_id,
                topic_id,
                1 if status == "needs_revision" else 0,
                timestamp,
                timestamp,
            ),
        )


# --------------------------------------------------------------------------- #
# Study activity
# --------------------------------------------------------------------------- #

def get_activity(activity_id: str) -> dict[str, Any] | None:
    return query_one("SELECT * FROM study_activities WHERE id = ?", (activity_id,))


def activity_by_duplicate(subject_id: str, duplicate_key: str) -> dict[str, Any] | None:
    if not duplicate_key:
        return None
    return query_one(
        "SELECT * FROM study_activities WHERE subject_id = ? AND duplicate_key = ?",
        (subject_id, duplicate_key),
    )


def list_activities(subject_id: str, limit: int = 12) -> list[dict[str, Any]]:
    return query_all(
        "SELECT * FROM study_activities WHERE subject_id = ?"
        " ORDER BY created_at DESC, rowid DESC LIMIT ?",
        (subject_id, max(1, min(int(limit), 100))),
    )


def activity_totals(
    subject_id: str, topic_id: str = ""
) -> dict[str, dict[str, Any]]:
    """Study totals grouped by topic, or one entry for the whole subject."""
    clauses = ["subject_id = ?", "topic_id IS NOT NULL"]
    params: list[Any] = [subject_id]
    if topic_id:
        clauses.append("topic_id = ?")
        params.append(topic_id)
    rows = query_all(
        f"""
        SELECT topic_id,
               COUNT(*) AS sessions,
               COALESCE(SUM(minutes), 0) AS minutes,
               SUM(CASE WHEN kind = 'revision' THEN 1 ELSE 0 END) AS revision_sessions,
               MAX(created_at) AS last_at
          FROM study_activities
         WHERE {' AND '.join(clauses)}
         GROUP BY topic_id
        """,
        tuple(params),
    )
    return {row["topic_id"]: row for row in rows}


def log_activity(
    *,
    subject_id: str,
    unit_id: str,
    topic_id: str,
    kind: str,
    minutes: int,
    note: str,
    duplicate_key: str,
) -> tuple[dict[str, Any] | None, bool]:
    """Log one study moment. A repeated duplicate key returns the same row."""
    if duplicate_key:
        existing = activity_by_duplicate(subject_id, duplicate_key)
        if existing:
            return existing, True

    timestamp = now_iso()
    activity_id = new_id("act")
    try:
        with transaction() as connection:
            connection.execute(
                """
                INSERT INTO study_activities (
                    id, subject_id, unit_id, topic_id, kind, minutes, note,
                    duplicate_key, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    activity_id,
                    subject_id,
                    unit_id,
                    topic_id,
                    kind,
                    int(minutes),
                    note[:300],
                    duplicate_key,
                    timestamp,
                ),
            )
            _touch_studied(
                connection,
                subject_id=subject_id,
                unit_id=unit_id,
                topic_id=topic_id,
                studied_at=timestamp,
            )
    except sqlite3.IntegrityError:
        if duplicate_key:
            existing = activity_by_duplicate(subject_id, duplicate_key)
            if existing:
                return existing, True
        raise
    return get_activity(activity_id), False


def activity_payload(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    return {
        "id": row["id"],
        "subjectId": row["subject_id"],
        "unitId": row["unit_id"],
        "topicId": row["topic_id"],
        "kind": row["kind"],
        "minutes": row["minutes"],
        "note": row["note"],
        "createdAt": row["created_at"],
    }


# --------------------------------------------------------------------------- #
# Evidence read from the existing Phase 4.2 / 4.3 tables
# --------------------------------------------------------------------------- #

def practice_answer_rows(subject_id: str, topic_id: str = "") -> list[dict[str, Any]]:
    """Answers saved in submitted practice sessions; in-progress work is excluded."""
    clause = " AND sq.topic_id = ?" if topic_id else ""
    params: tuple[Any, ...] = (subject_id, topic_id) if topic_id else (subject_id,)
    return query_all(
        f"""
        SELECT sq.topic_id, sq.question_type, sq.correct_option,
               a.answer, a.selected_option
          FROM practice_answers a
          JOIN practice_session_questions sq ON sq.id = a.session_question_id
          JOIN practice_sessions s ON s.id = a.session_id
         WHERE s.subject_id = ? AND s.status = 'submitted'{clause}
        """,
        params,
    )


def submitted_session_count(subject_id: str) -> int:
    row = query_one(
        "SELECT COUNT(*) AS n FROM practice_sessions WHERE subject_id = ?"
        " AND status = 'submitted'",
        (subject_id,),
    )
    return int(row["n"]) if row else 0


def pyq_topic_counts(subject_id: str) -> dict[str, int]:
    rows = query_all(
        """
        SELECT topic_id, COUNT(*) AS n
          FROM pyq_questions
         WHERE subject_id = ? AND topic_id IS NOT NULL
         GROUP BY topic_id
        """,
        (subject_id,),
    )
    return {row["topic_id"]: int(row["n"]) for row in rows}


def pyq_question_count(subject_id: str) -> int:
    row = query_one(
        "SELECT COUNT(*) AS n FROM pyq_questions WHERE subject_id = ?", (subject_id,)
    )
    return int(row["n"]) if row else 0


def ready_material_units(subject_id: str) -> set[str]:
    rows = query_all(
        "SELECT DISTINCT unit_id FROM study_materials WHERE subject_id = ?"
        " AND status = 'ready' AND unit_id IS NOT NULL",
        (subject_id,),
    )
    return {row["unit_id"] for row in rows}


def ready_material_count(subject_id: str) -> int:
    row = query_one(
        "SELECT COUNT(*) AS n FROM study_materials WHERE subject_id = ?"
        " AND status = 'ready'",
        (subject_id,),
    )
    return int(row["n"]) if row else 0


def saved_answer_counts(subject_id: str, topic_id: str = "") -> dict[str, int]:
    clause = " AND topic_id = ?" if topic_id else ""
    params: tuple[Any, ...] = (subject_id, topic_id) if topic_id else (subject_id,)
    rows = query_all(
        "SELECT topic_id, COUNT(*) AS n FROM saved_answers WHERE subject_id = ?"
        f"{clause} GROUP BY topic_id",
        params,
    )
    return {row["topic_id"]: int(row["n"]) for row in rows}


def subject_activity_counts(subject_id: str) -> dict[str, int]:
    """Small counts for the subject delete confirmation dialog."""
    row = query_one(
        """
        SELECT (SELECT COUNT(*) FROM topic_progress WHERE subject_id = ?) AS progress,
               (SELECT COUNT(*) FROM study_activities WHERE subject_id = ?) AS activities,
               (SELECT COUNT(*) FROM exam_plans WHERE subject_id = ?) AS plans
        """,
        (subject_id, subject_id, subject_id),
    )
    assert row is not None
    return {
        "progressTopics": int(row["progress"]),
        "studyActivities": int(row["activities"]),
        "examPlans": int(row["plans"]),
    }
