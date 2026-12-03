"""Phase 4.4 persistence for exam rescue plans, sessions and revisions.

A plan stores its deterministic evidence summary and one row per scheduled
study session. Replanning keeps completed sessions, replaces only the pending
ones and records why the schedule changed.
"""

from __future__ import annotations

import json
from typing import Any, Iterable

from database.db import execute, query_all, query_one, transaction
from models.subject import new_id, now_iso

PLAN_STATUSES = ("active", "archived")
TASK_STATUSES = ("pending", "completed", "skipped")


def get_plan(plan_id: str) -> dict[str, Any] | None:
    return query_one("SELECT * FROM exam_plans WHERE id = ?", (plan_id,))


def list_plans(subject_id: str = "", limit: int = 50) -> list[dict[str, Any]]:
    if subject_id:
        return query_all(
            "SELECT * FROM exam_plans WHERE subject_id = ?"
            " ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (subject_id, max(1, min(int(limit), 200))),
        )
    return query_all(
        "SELECT * FROM exam_plans ORDER BY created_at DESC, rowid DESC LIMIT ?",
        (max(1, min(int(limit), 200)),),
    )


def tasks(plan_id: str, status: str = "") -> list[dict[str, Any]]:
    if status:
        return query_all(
            "SELECT * FROM exam_plan_tasks WHERE plan_id = ? AND status = ?"
            " ORDER BY position, rowid",
            (plan_id, status),
        )
    return query_all(
        "SELECT * FROM exam_plan_tasks WHERE plan_id = ? ORDER BY position, rowid",
        (plan_id,),
    )


def pending_tasks(plan_id: str) -> list[dict[str, Any]]:
    return tasks(plan_id, "pending")


def completed_tasks(plan_id: str) -> list[dict[str, Any]]:
    return tasks(plan_id, "completed")


def task_row(plan_id: str, task_id: str) -> dict[str, Any] | None:
    return query_one(
        "SELECT * FROM exam_plan_tasks WHERE id = ? AND plan_id = ?",
        (task_id, plan_id),
    )


def revisions(plan_id: str) -> list[dict[str, Any]]:
    return query_all(
        "SELECT * FROM exam_plan_revisions WHERE plan_id = ? ORDER BY sequence, rowid",
        (plan_id,),
    )


def _insert_tasks(
    connection,
    plan_id: str,
    subject_id: str,
    tasks: Iterable[dict[str, Any]],
    timestamp: str,
) -> None:
    for position, task in enumerate(tasks):
        connection.execute(
            """
            INSERT INTO exam_plan_tasks (
                id, plan_id, subject_id, position, day, unit_id, topic_id,
                unit_title, topic_title, priority_score, priority_band, minutes,
                activity, reason, status, completed_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', NULL, ?, ?)
            """,
            (
                new_id("task"),
                plan_id,
                subject_id,
                position,
                int(task["day"]),
                task.get("unitId") or None,
                task.get("topicId") or None,
                str(task.get("unitTitle") or "")[:180],
                str(task.get("topicTitle") or "")[:240],
                float(task.get("priorityScore") or 0),
                task.get("priorityBand") or "medium",
                int(task.get("minutes") or 0),
                str(task.get("activity") or "")[:120],
                str(task.get("reason") or "")[:600],
                timestamp,
                timestamp,
            ),
        )


def _insert_revision(
    connection,
    plan_id: str,
    sequence: int,
    reason: str,
    detail: dict[str, Any],
    timestamp: str,
) -> None:
    connection.execute(
        """
        INSERT INTO exam_plan_revisions (id, plan_id, sequence, reason, detail, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            new_id("revision"),
            plan_id,
            int(sequence),
            reason[:240],
            json.dumps(detail or {}),
            timestamp,
        ),
    )


def create_plan(
    *,
    subject_id: str,
    exam_date: str,
    daily_minutes: int,
    intensity: str,
    summary: dict[str, Any],
    tasks: Iterable[dict[str, Any]],
    reason: str,
    detail: dict[str, Any],
) -> dict[str, Any]:
    plan_id = new_id("examplan")
    timestamp = now_iso()
    prepared = list(tasks)
    with transaction() as connection:
        connection.execute(
            """
            INSERT INTO exam_plans (
                id, subject_id, exam_date, daily_minutes, intensity, status,
                summary, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?)
            """,
            (
                plan_id,
                subject_id,
                exam_date,
                int(daily_minutes),
                intensity,
                json.dumps(summary or {}),
                timestamp,
                timestamp,
            ),
        )
        _insert_tasks(connection, plan_id, subject_id, prepared, timestamp)
        _insert_revision(connection, plan_id, 1, reason, detail, timestamp)
    row = get_plan(plan_id)
    assert row is not None
    return row


def update_plan(plan_id: str, **fields: Any) -> dict[str, Any] | None:
    allowed = {"exam_date", "daily_minutes", "intensity", "status", "summary"}
    updates = {key: value for key, value in fields.items() if key in allowed}
    if not updates:
        return get_plan(plan_id)
    if "summary" in updates:
        updates["summary"] = json.dumps(updates["summary"] or {})
    updates["updated_at"] = now_iso()
    assignments = ", ".join(f"{key} = ?" for key in updates)
    execute(
        f"UPDATE exam_plans SET {assignments} WHERE id = ?",
        (*updates.values(), plan_id),
    )
    return get_plan(plan_id)


def replace_pending_tasks(
    plan_id: str,
    *,
    summary: dict[str, Any],
    tasks: Iterable[dict[str, Any]],
    reason: str,
    detail: dict[str, Any],
) -> dict[str, Any] | None:
    """Keep completed sessions, replace the pending ones and record the change."""
    timestamp = now_iso()
    prepared = list(tasks)
    with transaction() as connection:
        plan = connection.execute(
            "SELECT subject_id FROM exam_plans WHERE id = ?", (plan_id,)
        ).fetchone()
        if not plan:
            return None
        connection.execute(
            "DELETE FROM exam_plan_tasks WHERE plan_id = ? AND status <> 'completed'",
            (plan_id,),
        )
        _insert_tasks(connection, plan_id, plan["subject_id"], prepared, timestamp)
        connection.execute(
            "UPDATE exam_plans SET summary = ?, updated_at = ? WHERE id = ?",
            (json.dumps(summary or {}), timestamp, plan_id),
        )
        latest = connection.execute(
            "SELECT COALESCE(MAX(sequence), 0) AS n FROM exam_plan_revisions"
            " WHERE plan_id = ?",
            (plan_id,),
        ).fetchone()
        _insert_revision(connection, plan_id, int(latest["n"]) + 1, reason, detail, timestamp)
    return get_plan(plan_id)


def set_task_status(
    plan_id: str, task_id: str, status: str, *, timestamp: str | None = None
) -> dict[str, Any] | None:
    stamp = timestamp or now_iso()
    execute(
        "UPDATE exam_plan_tasks SET status = ?, completed_at = ?, updated_at = ?"
        " WHERE id = ? AND plan_id = ?",
        (status, stamp if status == "completed" else None, stamp, task_id, plan_id),
    )
    return task_row(plan_id, task_id)


def complete_task(
    plan_id: str, task_id: str, timestamp: str
) -> dict[str, Any] | None:
    """Complete a planned session and log the time it actually used, once."""
    with transaction() as connection:
        task = connection.execute(
            "SELECT * FROM exam_plan_tasks WHERE id = ? AND plan_id = ?",
            (task_id, plan_id),
        ).fetchone()
        if not task:
            return None
        connection.execute(
            "UPDATE exam_plan_tasks SET status = 'completed', completed_at = ?,"
            " updated_at = ? WHERE id = ?",
            (timestamp, timestamp, task_id),
        )
        connection.execute(
            """
            INSERT INTO study_activities (
                id, subject_id, unit_id, topic_id, kind, minutes, note,
                duplicate_key, created_at
            ) VALUES (?, ?, ?, ?, 'plan', ?, ?, ?, ?)
            ON CONFLICT DO NOTHING
            """,
            (
                new_id("act"),
                task["subject_id"],
                task["unit_id"],
                task["topic_id"],
                int(task["minutes"] or 0),
                "Exam plan session",
                f"exam-task:{task_id}",
                timestamp,
            ),
        )
        if task["topic_id"]:
            connection.execute(
                """
                INSERT INTO topic_progress (
                    id, subject_id, unit_id, topic_id, needs_revision,
                    last_studied_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 0, ?, ?, ?)
                ON CONFLICT(topic_id) DO UPDATE SET
                    last_studied_at = excluded.last_studied_at,
                    updated_at = excluded.updated_at
                """,
                (
                    new_id("tprog"),
                    task["subject_id"],
                    task["unit_id"],
                    task["topic_id"],
                    timestamp,
                    timestamp,
                    timestamp,
                ),
            )
    return task_row(plan_id, task_id)


def delete_plan(plan_id: str) -> dict[str, Any] | None:
    plan = get_plan(plan_id)
    if not plan:
        return None
    counts = query_one(
        """
        SELECT (SELECT COUNT(*) FROM exam_plan_tasks WHERE plan_id = ?) AS tasks,
               (SELECT COUNT(*) FROM exam_plan_revisions WHERE plan_id = ?) AS revisions
        """,
        (plan_id, plan_id),
    )
    execute("DELETE FROM exam_plans WHERE id = ?", (plan_id,))
    return {
        **plan,
        "tasks": int(counts["tasks"]) if counts else 0,
        "revisions": int(counts["revisions"]) if counts else 0,
    }
