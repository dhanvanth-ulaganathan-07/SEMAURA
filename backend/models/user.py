"""User accounts, roles and profile data for multi-user SEMAURA."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from database.db import execute, query_all, query_one
from models.subject import new_id, now_iso

ROLES = ("student", "admin")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SEMESTERS = ("1", "2", "3", "4", "5", "6", "7", "8", "Semester 1", "Semester 2", "Semester 3", "Semester 4", "Semester 5", "Semester 6", "Semester 7", "Semester 8")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_user_id() -> str:
    return f"usr-{uuid.uuid4().hex[:12]}"


def valid_email(value: str) -> bool:
    return bool(EMAIL_RE.fullmatch((value or "").strip()))


def valid_semester(value: str) -> bool:
    text = str(value or "").strip()
    if text in SEMESTERS:
        return True
    # Accept a few common variants.
    lowered = text.lower().replace("semester", "").strip()
    return lowered in {"1", "2", "3", "4", "5", "6", "7", "8"}


def create_user(
    *,
    name: str,
    email: str,
    password_hash: str,
    role: str = "student",
    semester: str = "",
    college: str = "",
    department: str = "",
    password_hint: str = "",
    must_change_password: bool = False,
) -> dict[str, Any]:
    user_id = new_user_id()
    timestamp = _now()
    execute(
        """
        INSERT INTO users (
            id, name, email, password_hash, role, semester, college, department,
            password_hint, must_change_password, password_version, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            name.strip()[:160],
            email.strip().lower()[:200],
            password_hash,
            role if role in ROLES else "student",
            semester.strip()[:40],
            college.strip()[:160],
            department.strip()[:120],
            password_hint.strip()[:200],
            1 if must_change_password else 0,
            0,
            timestamp,
            timestamp,
        ),
    )
    row = get_user(user_id)
    assert row is not None
    return row


def get_user(user_id: str) -> dict[str, Any] | None:
    return query_one("SELECT * FROM users WHERE id = ?", (user_id,))


def get_user_by_email(email: str) -> dict[str, Any] | None:
    return query_one("SELECT * FROM users WHERE email = ?", (email.strip().lower(),))


def get_user_by_identifier(identifier: str) -> dict[str, Any] | None:
    # Admins may log in with "admin@123" even though it is not an email.
    value = (identifier or "").strip()
    row = query_one("SELECT * FROM users WHERE email = ?", (value.lower(),))
    if row:
        return row
    return query_one("SELECT * FROM users WHERE name = ? OR id = ?", (value, value))


def list_students(query: str = "", department: str = "", semester: str = "", status: str = "") -> list[dict[str, Any]]:
    clauses = ["role = 'student'"]
    params: list[Any] = []
    if query.strip():
        clauses.append("name LIKE ?")
        params.append(f"%{query.strip()}%")
    if department.strip():
        clauses.append("department = ?")
        params.append(department.strip())
    if semester.strip():
        clauses.append("semester = ?")
        params.append(semester.strip())
    if status.strip() in ("active", "blocked"):
        clauses.append("account_status = ?")
        params.append(status.strip())
    where = " AND ".join(clauses)
    return query_all(
        f"SELECT id, name, department, semester, account_status, blocked_at, block_reason, block_disclose FROM users WHERE {where} ORDER BY created_at DESC",
        tuple(params),
    )


def count_students() -> int:
    row = query_one("SELECT COUNT(*) AS n FROM users WHERE role = 'student'")
    return int(row["n"]) if row else 0


def update_profile(user_id: str, **fields: Any) -> dict[str, Any] | None:
    allowed = {"name", "semester", "college", "department"}
    updates = {key: value for key, value in fields.items() if key in allowed}
    if updates:
        updates["updated_at"] = _now()
        assignments = ", ".join(f"{key} = ?" for key in updates)
        execute(f"UPDATE users SET {assignments} WHERE id = ?", (*updates.values(), user_id))
    return get_user(user_id)


def set_password_hash(user_id: str, password_hash: str, *, must_change: bool = False) -> None:
    execute(
        "UPDATE users SET password_hash = ?, must_change_password = ?, password_version = password_version + 1, updated_at = ? WHERE id = ?",
        (password_hash, 1 if must_change else 0, _now(), user_id),
    )


def clear_must_change(user_id: str) -> None:
    execute("UPDATE users SET must_change_password = 0, updated_at = ? WHERE id = ?", (_now(), user_id))


def user_payload(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "role": row["role"],
        "semester": row["semester"],
        "college": row["college"],
        "department": row["department"],
        "mustChangePassword": bool(row["must_change_password"]),
        "passwordVersion": int(row.get("password_version", 0) or 0),
        "accountStatus": row.get("account_status") or "active",
        "createdAt": row["created_at"],
    }


def student_list_payload(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "id": row["id"],
            "name": row["name"],
            "department": row["department"],
            "semester": row["semester"],
            "status": row.get("account_status") or "active",
        }
        for row in rows
    ]


def block_user(
    user_id: str,
    *,
    admin_id: str,
    reason: str,
    note: str = "",
    disclose: bool = False,
) -> dict[str, Any] | None:
    timestamp = _now()
    execute(
        """UPDATE users SET account_status = 'blocked', blocked_at = ?, blocked_by = ?,
           block_reason = ?, block_note = ?, block_disclose = ?, unblocked_at = NULL,
           unblocked_by = NULL, updated_at = ? WHERE id = ?""",
        (timestamp, admin_id, reason.strip()[:200], note.strip()[:1000], 1 if disclose else 0, timestamp, user_id),
    )
    _record_audit(user_id, "block", reason, note, disclose, admin_id, timestamp)
    return get_user(user_id)


def unblock_user(user_id: str, *, admin_id: str) -> dict[str, Any] | None:
    timestamp = _now()
    execute(
        """UPDATE users SET account_status = 'active', unblocked_at = ?, unblocked_by = ?,
           updated_at = ? WHERE id = ?""",
        (timestamp, admin_id, timestamp, user_id),
    )
    _record_audit(user_id, "unblock", "", "", False, admin_id, timestamp)
    return get_user(user_id)


def _record_audit(
    user_id: str,
    action: str,
    reason: str,
    note: str,
    disclosed: bool,
    performed_by: str,
    performed_at: str,
) -> None:
    from models.subject import new_id
    execute(
        """INSERT INTO account_status_audit
           (id, user_id, action, reason, note, disclosed, performed_by, performed_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            new_id("audit"),
            user_id,
            action,
            reason.strip()[:200],
            note.strip()[:1000],
            1 if disclosed else 0,
            performed_by,
            performed_at,
        ),
    )


def list_account_status_events(user_id: str) -> list[dict[str, Any]]:
    return query_all(
        """SELECT id, action, reason, note, disclosed, performed_by, performed_at
           FROM account_status_audit WHERE user_id = ? ORDER BY performed_at DESC""",
        (user_id,),
    )
