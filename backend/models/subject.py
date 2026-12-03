"""Subject records and the small utilities shared by the model layer."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from database.db import execute, query_all, query_one

DISCIPLINES = ("algorithms", "systems", "data", "math")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def discipline_for(name: str) -> str:
    value = (name or "").lower()
    if re.search(r"data|database|sql|information system", value):
        return "data"
    if re.search(r"operating|system|network|architecture|compiler|security", value):
        return "systems"
    if re.search(r"algorithm|data structure|program|comput|software", value):
        return "algorithms"
    if re.search(r"math|discrete|statistic|calculus|algebra|probability|number", value):
        return "math"
    return "algorithms"


def clean_code(code: str | None) -> str:
    value = (code or "").strip()
    if not value or value.upper() == "SEM 000":
        return ""
    return value[:24]


def create_subject(
    *,
    name: str,
    code: str = "",
    semester: str = "",
    exam_date: str | None = None,
    discipline: str | None = None,
    name_source: str = "filename",
    meta: dict[str, Any] | None = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    subject_id = new_id("sub")
    timestamp = now_iso()
    execute(
        """
        INSERT INTO subjects (id, user_id, name, code, semester, exam_date, discipline, name_source, meta, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            subject_id,
            user_id,
            name.strip()[:160],
            clean_code(code),
            semester.strip()[:40],
            exam_date or None,
            discipline if discipline in DISCIPLINES else discipline_for(name),
            name_source,
            json.dumps(meta or {}),
            timestamp,
            timestamp,
        ),
    )
    row = get_subject(subject_id)
    assert row is not None
    return row


def get_subject(subject_id: str) -> dict[str, Any] | None:
    return query_one("SELECT * FROM subjects WHERE id = ?", (subject_id,))

def get_subject_for_user(subject_id: str, user_id: str) -> dict[str, Any] | None:
    return query_one("SELECT * FROM subjects WHERE id = ? AND user_id = ?", (subject_id, user_id))

def list_subjects(user_id: str | None = None) -> list[dict[str, Any]]:
    if user_id:
        return query_all("SELECT * FROM subjects WHERE user_id = ? ORDER BY created_at DESC", (user_id,))
    return query_all("SELECT * FROM subjects ORDER BY created_at DESC")


def update_subject(subject_id: str, **fields: Any) -> dict[str, Any] | None:
    allowed = {"name", "code", "semester", "exam_date", "discipline", "name_source", "meta"}
    updates = {key: value for key, value in fields.items() if key in allowed}
    if updates:
        if "meta" in updates:
            updates["meta"] = json.dumps(updates["meta"])
        updates["updated_at"] = now_iso()
        assignments = ", ".join(f"{key} = ?" for key in updates)
        execute(f"UPDATE subjects SET {assignments} WHERE id = ?", (*updates.values(), subject_id))
    return get_subject(subject_id)


def delete_subject(subject_id: str) -> None:
    execute("DELETE FROM subjects WHERE id = ?", (subject_id,))


def subject_meta(subject: dict[str, Any]) -> dict[str, Any]:
    try:
        value = json.loads(subject.get("meta") or "{}")
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}
