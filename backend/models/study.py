"""Persistence for the Phase 3 tutor: cache, conversations and saved answers."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from database.db import execute, query_all, query_one
from models.subject import new_id


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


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


# --------------------------------------------------------------------------- #
# Generated content cache
# --------------------------------------------------------------------------- #


def get_generated(
    subject_id: str,
    topic_id: str,
    unit_id: str,
    mode: str,
    cache_key: str,
) -> dict[str, Any] | None:
    return query_one(
        """
        SELECT * FROM generated_content
        WHERE subject_id = ? AND topic_id = ? AND unit_id = ? AND mode = ? AND cache_key = ?
        """,
        (subject_id, topic_id or "", unit_id or "", mode, cache_key),
    )


def save_generated(
    *,
    subject_id: str,
    topic_id: str,
    unit_id: str,
    mode: str,
    cache_key: str,
    title: str,
    payload: dict[str, Any],
    source_type: str,
    warnings: list[str],
) -> dict[str, Any]:
    existing = get_generated(subject_id, topic_id, unit_id, mode, cache_key)
    timestamp = _now()
    if existing:
        execute(
            """
            UPDATE generated_content
               SET title = ?, payload = ?, source_type = ?, warnings = ?, updated_at = ?
             WHERE id = ?
            """,
            (
                title[:180],
                json.dumps(payload),
                source_type,
                json.dumps(warnings),
                timestamp,
                existing["id"],
            ),
        )
        refreshed = query_one("SELECT * FROM generated_content WHERE id = ?", (existing["id"],))
        assert refreshed is not None
        return refreshed

    row_id = new_id("gen")
    execute(
        """
        INSERT INTO generated_content (
            id, subject_id, topic_id, unit_id, mode, cache_key, title, payload,
            source_type, warnings, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            row_id,
            subject_id,
            topic_id or "",
            unit_id or "",
            mode,
            cache_key,
            title[:180],
            json.dumps(payload),
            source_type,
            json.dumps(warnings),
            timestamp,
            timestamp,
        ),
    )
    row = query_one("SELECT * FROM generated_content WHERE id = ?", (row_id,))
    assert row is not None
    return row


def generated_response(row: dict[str, Any], *, cached: bool) -> dict[str, Any]:
    payload = _json_dict(row["payload"])
    return {
        "id": row["id"],
        "subjectId": row["subject_id"],
        "topicId": row["topic_id"] or None,
        "unitId": row["unit_id"] or None,
        "mode": row["mode"],
        "title": payload.get("title") or row["title"],
        "sections": payload.get("sections") or [],
        "sourceType": row["source_type"],
        "warnings": _json_list(row["warnings"]),
        "cached": cached,
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


# --------------------------------------------------------------------------- #
# Conversations
# --------------------------------------------------------------------------- #


def create_chat_session(
    *,
    client_id: str,
    subject_id: str,
    topic_id: str,
    unit_id: str,
    title: str,
) -> dict[str, Any]:
    session_id = new_id("chat")
    timestamp = _now()
    execute(
        """
        INSERT INTO chat_sessions (id, client_id, subject_id, topic_id, unit_id, title, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (session_id, client_id, subject_id, topic_id, unit_id or "", title[:180], timestamp, timestamp),
    )
    session = query_one("SELECT * FROM chat_sessions WHERE id = ?", (session_id,))
    assert session is not None
    return session


def list_chat_sessions(client_id: str, subject_id: str, topic_id: str | None = None) -> list[dict[str, Any]]:
    if topic_id:
        return query_all(
            """
            SELECT s.*, (SELECT COUNT(*) FROM chat_messages m WHERE m.session_id = s.id) AS message_count
              FROM chat_sessions s
             WHERE s.client_id = ? AND s.subject_id = ? AND s.topic_id = ?
             ORDER BY s.updated_at DESC
            """,
            (client_id, subject_id, topic_id),
        )
    return query_all(
        """
        SELECT s.*, (SELECT COUNT(*) FROM chat_messages m WHERE m.session_id = s.id) AS message_count
          FROM chat_sessions s
         WHERE s.client_id = ? AND s.subject_id = ?
         ORDER BY s.updated_at DESC
        """,
        (client_id, subject_id),
    )


def chat_session(client_id: str, session_id: str) -> dict[str, Any] | None:
    return query_one(
        "SELECT * FROM chat_sessions WHERE id = ? AND client_id = ?",
        (session_id, client_id),
    )


def touch_chat_session(session_id: str, title: str | None = None) -> None:
    if title:
        execute(
            "UPDATE chat_sessions SET title = ?, updated_at = ? WHERE id = ?",
            (title[:180], _now(), session_id),
        )
    else:
        execute("UPDATE chat_sessions SET updated_at = ? WHERE id = ?", (_now(), session_id))


def delete_chat_session(client_id: str, session_id: str) -> bool:
    return (
        execute(
            "DELETE FROM chat_sessions WHERE id = ? AND client_id = ?",
            (session_id, client_id),
        )
        > 0
    )


def session_payload(row: dict[str, Any], message_count: int | None = None) -> dict[str, Any]:
    return {
        "id": row["id"],
        "subjectId": row["subject_id"],
        "topicId": row["topic_id"],
        "unitId": row["unit_id"] or None,
        "title": row["title"],
        "messageCount": int(row["message_count"] if message_count is None and "message_count" in row else message_count or 0),
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


# --------------------------------------------------------------------------- #
# Messages
# --------------------------------------------------------------------------- #


def add_message(session_id: str, role: str, sections: list[dict[str, Any]], text: str) -> dict[str, Any]:
    message_id = new_id("msg")
    execute(
        """
        INSERT INTO chat_messages (id, session_id, role, text, blocks, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (message_id, session_id, role, text[:4000], json.dumps(sections), _now()),
    )
    touch_chat_session(session_id)
    row = query_one("SELECT * FROM chat_messages WHERE id = ?", (message_id,))
    assert row is not None
    return row


def list_messages(session_id: str) -> list[dict[str, Any]]:
    return query_all(
        "SELECT * FROM chat_messages WHERE session_id = ? ORDER BY created_at, rowid",
        (session_id,),
    )


def delete_last_assistant_message(session_id: str) -> bool:
    row = query_one(
        "SELECT id, role FROM chat_messages WHERE session_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (session_id,),
    )
    if not row or row["role"] != "assistant":
        return False
    execute("DELETE FROM chat_messages WHERE id = ?", (row["id"],))
    return True


def message_payload(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "role": row["role"],
        "text": row["text"],
        "sections": _json_list(row["blocks"]),
        "createdAt": row["created_at"],
    }


# --------------------------------------------------------------------------- #
# Saved answers
# --------------------------------------------------------------------------- #


def save_answer(
    *,
    client_id: str,
    subject_id: str,
    topic_id: str,
    unit_id: str,
    mode: str,
    title: str,
    payload: dict[str, Any],
    source_type: str,
    warnings: list[str],
) -> dict[str, Any]:
    saved_id = new_id("saved")
    execute(
        """
        INSERT INTO saved_answers (
            id, client_id, subject_id, topic_id, unit_id, mode, title, payload,
            source_type, warnings, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            saved_id,
            client_id,
            subject_id,
            topic_id or "",
            unit_id or "",
            mode,
            title[:180],
            json.dumps(payload),
            source_type,
            json.dumps(warnings),
            _now(),
        ),
    )
    row = query_one("SELECT * FROM saved_answers WHERE id = ?", (saved_id,))
    assert row is not None
    return row


def list_saved_answers(client_id: str, subject_id: str) -> list[dict[str, Any]]:
    return query_all(
        "SELECT * FROM saved_answers WHERE client_id = ? AND subject_id = ? ORDER BY created_at DESC",
        (client_id, subject_id),
    )


def delete_saved_answer(client_id: str, saved_id: str) -> bool:
    return (
        execute(
            "DELETE FROM saved_answers WHERE id = ? AND client_id = ?",
            (saved_id, client_id),
        )
        > 0
    )


def saved_payload(row: dict[str, Any]) -> dict[str, Any]:
    payload = _json_dict(row["payload"])
    return {
        "id": row["id"],
        "subjectId": row["subject_id"],
        "topicId": row["topic_id"] or None,
        "unitId": row["unit_id"] or None,
        "mode": row["mode"],
        "title": row["title"],
        "sections": payload.get("sections") or [],
        "sourceType": row["source_type"],
        "warnings": _json_list(row["warnings"]),
        "createdAt": row["created_at"],
    }
