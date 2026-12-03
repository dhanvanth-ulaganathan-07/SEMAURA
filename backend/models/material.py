"""Uploaded study materials (PDF, DOCX, TXT) and their extracted text."""

from __future__ import annotations

import json
from typing import Any

from database.db import execute, query_all, query_one
from models.subject import new_id, now_iso

STATUSES = ("processing", "ready", "failed")
FILE_TYPES = ("pdf", "docx", "txt")
DEFAULT_LIST_LIMIT = 500

_SELECT = """
    SELECT m.*, s.name AS subject_name, u.unit_number, u.title AS unit_title
      FROM study_materials m
      JOIN subjects s ON s.id = m.subject_id
      LEFT JOIN units u ON u.id = m.unit_id
"""


def _like(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _warnings(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(item) for item in raw]
    try:
        value = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return [str(item) for item in value] if isinstance(value, list) else []


def get_material(material_id: str) -> dict[str, Any] | None:
    return query_one(f"{_SELECT} WHERE m.id = ?", (material_id,))


def list_materials(
    *,
    subject_id: str = "",
    file_type: str = "",
    query: str = "",
    limit: int = DEFAULT_LIST_LIMIT,
    user_id: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if subject_id:
        clauses.append("m.subject_id = ?")
        params.append(subject_id)
    if user_id:
        clauses.append("m.subject_id IN (SELECT id FROM subjects WHERE user_id = ?)")
        params.append(user_id)
    if file_type:
        clauses.append("m.file_type = ?")
        params.append(file_type)
    term = (query or "").strip()
    if term:
        clauses.append(
            "(m.original_name LIKE ? ESCAPE '\\' OR m.extracted_text LIKE ? ESCAPE '\\')"
        )
        params.extend((_like(term), _like(term)))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(limit, DEFAULT_LIST_LIMIT)))
    return query_all(
        f"{_SELECT}{where} ORDER BY m.created_at DESC, m.id LIMIT ?",
        tuple(params),
    )


def create_material(
    *,
    subject_id: str,
    unit_id: str | None,
    original_name: str,
    stored_name: str,
    file_type: str,
    mime_type: str,
    size: int,
    page_count: int | None,
    status: str,
    message: str,
    error_code: str | None = None,
    error_message: str | None = None,
    extracted_text: str = "",
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    material_id = new_id("mat")
    timestamp = now_iso()
    execute(
        """
        INSERT INTO study_materials (
            id, subject_id, unit_id, original_name, stored_name, file_type, mime_type,
            size, page_count, status, message, error_code, error_message,
            extracted_text, text_chars, warnings, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            material_id,
            subject_id,
            unit_id or None,
            original_name,
            stored_name,
            file_type,
            mime_type,
            size,
            page_count,
            status if status in STATUSES else "failed",
            message,
            error_code,
            error_message,
            extracted_text,
            len(extracted_text),
            json.dumps(warnings or []),
            timestamp,
            timestamp,
        ),
    )
    row = get_material(material_id)
    assert row is not None
    return row


def update_material(material_id: str, **fields: Any) -> dict[str, Any] | None:
    allowed = {
        "original_name",
        "unit_id",
        "message",
        "status",
        "error_code",
        "error_message",
        "extracted_text",
        "warnings",
        "page_count",
    }
    updates = {key: value for key, value in fields.items() if key in allowed}
    if "extracted_text" in updates:
        updates["text_chars"] = len(updates["extracted_text"] or "")
    if "warnings" in updates and not isinstance(updates["warnings"], str):
        updates["warnings"] = json.dumps(updates["warnings"])
    if not updates:
        return get_material(material_id)
    updates["updated_at"] = now_iso()
    assignments = ", ".join(f"{key} = ?" for key in updates)
    execute(
        f"UPDATE study_materials SET {assignments} WHERE id = ?",
        (*updates.values(), material_id),
    )
    return get_material(material_id)


def delete_material(material_id: str) -> dict[str, Any] | None:
    row = get_material(material_id)
    if not row:
        return None
    execute("DELETE FROM study_materials WHERE id = ?", (material_id,))
    return row


def material_payload(
    row: dict[str, Any] | None,
    *,
    preview_chars: int = 0,
) -> dict[str, Any] | None:
    if not row:
        return None
    text = row["extracted_text"] or ""
    limit = max(0, preview_chars)
    preview = text[:limit] if limit else ""
    error = None
    if row["error_code"] or row["error_message"]:
        error = {
            "code": row["error_code"] or "extraction_failed",
            "message": row["error_message"] or "Text extraction failed.",
        }
    return {
        "id": row["id"],
        "subjectId": row["subject_id"],
        "subjectName": row["subject_name"],
        "unitId": row["unit_id"] or None,
        "unitNumber": row["unit_number"],
        "unitTitle": row["unit_title"],
        "name": row["original_name"],
        "fileType": row["file_type"],
        "mimeType": row["mime_type"],
        "size": row["size"],
        "pageCount": row["page_count"],
        "status": row["status"],
        "message": row["message"],
        "error": error,
        "textChars": row["text_chars"],
        "warnings": _warnings(row["warnings"]),
        "preview": preview,
        "previewChars": len(preview),
        "hasMoreText": len(preview) < len(text),
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }
