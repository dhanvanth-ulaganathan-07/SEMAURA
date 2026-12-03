"""Syllabus documents and the unit / topic / subtopic tree."""

from __future__ import annotations

import json
from typing import Any, Iterable

from database.db import execute, query_all, query_one, transaction
from errors import NotFound, ValidationError
from models.subject import new_id, now_iso, subject_meta

STAGE_LABELS = {
    2: "Extracting document text",
    3: "Identifying units and topics",
    4: "Organizing syllabus",
    5: "Final verification",
}

VALID_STATUSES = ("not-started", "learning", "completed")


def _json_list(raw: Any) -> list[Any]:
    if isinstance(raw, list):
        return raw
    try:
        value = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return value if isinstance(value, list) else []


def _json_dict(raw: Any) -> dict[str, Any]:
    try:
        value = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


# --------------------------------------------------------------------------- #
# Documents
# --------------------------------------------------------------------------- #


def get_document(document_id: str) -> dict[str, Any] | None:
    return query_one("SELECT * FROM documents WHERE id = ?", (document_id,))


def document_for_subject(subject_id: str) -> dict[str, Any] | None:
    return query_one("SELECT * FROM documents WHERE subject_id = ?", (subject_id,))


def create_document(
    *,
    subject_id: str,
    filename: str,
    stored_name: str,
    size: int,
    sha256: str,
    page_count: int | None = None,
    needs_ocr: bool = False,
) -> dict[str, Any]:
    document_id = new_id("doc")
    timestamp = now_iso()
    execute(
        """
        INSERT INTO documents (
            id, subject_id, filename, stored_name, size, sha256, page_count,
            status, stage, message, needs_ocr, warnings, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, 'processing', 2, ?, ?, '[]', ?, ?)
        """,
        (
            document_id,
            subject_id,
            filename,
            stored_name,
            size,
            sha256,
            page_count,
            1 if needs_ocr else 0,
            "Processing queued.",
            timestamp,
            timestamp,
        ),
    )
    row = get_document(document_id)
    assert row is not None
    return row


def update_document(document_id: str, **fields: Any) -> dict[str, Any] | None:
    allowed = {
        "filename",
        "stored_name",
        "size",
        "sha256",
        "page_count",
        "status",
        "stage",
        "message",
        "needs_ocr",
        "ocr_used",
        "parser",
        "warnings",
        "requires_verification",
        "error_code",
        "error_message",
        "text_chars",
        "meta",
    }
    updates = {key: value for key, value in fields.items() if key in allowed}
    if not updates:
        return get_document(document_id)
    for key in ("needs_ocr", "ocr_used", "requires_verification"):
        if key in updates:
            updates[key] = 1 if updates[key] else 0
    for key in ("warnings", "meta"):
        if key in updates and not isinstance(updates[key], str):
            updates[key] = json.dumps(updates[key])
    updates["updated_at"] = now_iso()
    assignments = ", ".join(f"{key} = ?" for key in updates)
    execute(f"UPDATE documents SET {assignments} WHERE id = ?", (*updates.values(), document_id))
    return get_document(document_id)


def delete_document(document_id: str) -> dict[str, Any] | None:
    document = get_document(document_id)
    if not document:
        return None
    execute("DELETE FROM documents WHERE id = ?", (document_id,))
    return document


def stage_label(stage: int) -> str:
    return STAGE_LABELS.get(stage, "Final verification")


def document_payload(document: dict[str, Any] | None) -> dict[str, Any] | None:
    if not document:
        return None
    status = document["status"]
    stage = int(document["stage"] or 2)
    if status == "ready":
        label = "Syllabus verified and ready"
    elif status == "failed":
        label = "Extraction stopped"
    else:
        label = stage_label(stage)
    error = None
    if document["error_code"] or document["error_message"]:
        error = {
            "code": document["error_code"] or "processing_failed",
            "message": document["error_message"] or "Processing failed.",
        }
    return {
        "id": document["id"],
        "subjectId": document["subject_id"],
        "filename": document["filename"],
        "size": document["size"],
        "pageCount": document["page_count"],
        "status": status,
        "stage": stage,
        "stageLabel": label,
        "message": document["message"],
        "needsOcr": bool(document["needs_ocr"]),
        "ocrUsed": bool(document["ocr_used"]),
        "parser": document["parser"],
        "requiresVerification": bool(document["requires_verification"]),
        "warnings": _json_list(document["warnings"]),
        "error": error,
        "textChars": document["text_chars"],
        "createdAt": document["created_at"],
        "updatedAt": document["updated_at"],
    }


def status_payload(document_id: str) -> dict[str, Any]:
    document = get_document(document_id)
    if not document:
        raise NotFound("That syllabus document no longer exists.")
    payload = document_payload(document)
    assert payload is not None
    payload["subjectId"] = document["subject_id"]
    payload["documentId"] = document["id"]
    payload["done"] = document["status"] in {"ready", "failed"}
    payload["retryable"] = document["status"] == "failed"
    return payload


# --------------------------------------------------------------------------- #
# Units / topics / subtopics
# --------------------------------------------------------------------------- #


def load_units(subject_id: str) -> list[dict[str, Any]]:
    units = query_all("SELECT * FROM units WHERE subject_id = ? ORDER BY position", (subject_id,))
    if not units:
        return []
    topics = query_all(
        """
        SELECT t.* FROM topics t
        JOIN units u ON u.id = t.unit_id
        WHERE u.subject_id = ?
        ORDER BY t.position
        """,
        (subject_id,),
    )
    subtopics = query_all(
        """
        SELECT s.* FROM subtopics s
        JOIN topics t ON t.id = s.topic_id
        JOIN units u ON u.id = t.unit_id
        WHERE u.subject_id = ?
        ORDER BY s.position
        """,
        (subject_id,),
    )
    by_topic: dict[str, list[dict[str, Any]]] = {}
    for row in subtopics:
        by_topic.setdefault(row["topic_id"], []).append({"id": row["id"], "name": row["name"]})
    by_unit: dict[str, list[dict[str, Any]]] = {}
    for row in topics:
        by_unit.setdefault(row["unit_id"], []).append(
            {
                "id": row["id"],
                "name": row["name"],
                "status": row["status"] if row["status"] in VALID_STATUSES else "not-started",
                "needsReview": bool(row["needs_review"]),
                "subtopics": by_topic.get(row["id"], []),
            }
        )
    return [
        {
            "id": unit["id"],
            "unitNumber": unit["unit_number"],
            "unitTitle": unit["title"],
            "needsVerification": bool(unit["needs_verification"]),
            "topics": by_unit.get(unit["id"], []),
        }
        for unit in units
    ]


def _existing_topic_statuses(subject_id: str) -> dict[tuple[int, str], str]:
    rows = query_all(
        """
        SELECT u.unit_number, t.name, t.status
        FROM topics t JOIN units u ON u.id = t.unit_id
        WHERE u.subject_id = ?
        """,
        (subject_id,),
    )
    return {(int(row["unit_number"]), row["name"].strip().lower()): row["status"] for row in rows}


def replace_units(
    subject_id: str,
    document_id: str,
    units: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Write freshly parsed units, keeping statuses where the wording matched."""
    previous = _existing_topic_statuses(subject_id)
    prepared = list(units)
    with transaction() as connection:
        connection.execute("DELETE FROM units WHERE subject_id = ?", (subject_id,))
        for position, unit in enumerate(prepared):
            unit_number = int(unit.get("unit_number") or position + 1)
            unit_id = new_id("unit")
            connection.execute(
                """
                INSERT INTO units (id, subject_id, document_id, unit_number, title, position, needs_verification)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    unit_id,
                    subject_id,
                    document_id,
                    unit_number,
                    str(unit.get("unit_title") or f"Unit {unit_number}")[:180],
                    position,
                    1 if unit.get("needs_verification") else 0,
                ),
            )
            for topic_position, topic in enumerate(unit.get("topics") or []):
                name = str(topic.get("name") or "").strip()
                if not name:
                    continue
                status = previous.get((unit_number, name.lower()), "not-started")
                topic_id = new_id("topic")
                connection.execute(
                    """
                    INSERT INTO topics (id, unit_id, name, position, status, needs_review)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        topic_id,
                        unit_id,
                        name[:240],
                        topic_position,
                        status if status in VALID_STATUSES else "not-started",
                        1 if topic.get("needs_review") else 0,
                    ),
                )
                for sub_position, subtitle in enumerate(topic.get("subtopics") or []):
                    label = str(subtitle or "").strip()
                    if not label:
                        continue
                    connection.execute(
                        "INSERT INTO subtopics (id, topic_id, name, position) VALUES (?, ?, ?, ?)",
                        (new_id("sub"), topic_id, label[:240], sub_position),
                    )
    return load_units(subject_id)


def save_units(subject_id: str, units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Apply an edited tree: rename, add and remove items in one transaction."""
    document = document_for_subject(subject_id)
    if not document:
        raise ValidationError("This subject has no uploaded syllabus document to edit.")
    with transaction() as connection:
        existing_units = {
            row["id"]: row
            for row in connection.execute("SELECT * FROM units WHERE subject_id = ?", (subject_id,))
        }
        kept_units: list[str] = []
        for position, unit in enumerate(units):
            unit_id = str(unit.get("id") or "")
            if unit_id not in existing_units:
                unit_id = new_id("unit")
            title = str(unit.get("title") or "").strip() or f"Unit {position + 1}"
            unit_number = int(unit.get("unit_number") or position + 1)
            if unit_id in existing_units:
                connection.execute(
                    "UPDATE units SET title = ?, unit_number = ?, position = ? WHERE id = ?",
                    (title[:180], unit_number, position, unit_id),
                )
            else:
                connection.execute(
                    """
                    INSERT INTO units (id, subject_id, document_id, unit_number, title, position, needs_verification)
                    VALUES (?, ?, ?, ?, ?, ?, 0)
                    """,
                    (unit_id, subject_id, document["id"], unit_number, title[:180], position),
                )
            kept_units.append(unit_id)

            existing_topics = {
                row["id"]: row
                for row in connection.execute("SELECT * FROM topics WHERE unit_id = ?", (unit_id,))
            }
            kept_topics: list[str] = []
            for topic_position, topic in enumerate(unit.get("topics") or []):
                name = str(topic.get("name") or "").strip()
                if not name:
                    continue
                topic_id = str(topic.get("id") or "")
                status = str(topic.get("status") or "")
                if status not in VALID_STATUSES:
                    status = existing_topics.get(topic_id, {}).get("status", "not-started")
                if topic_id in existing_topics:
                    connection.execute(
                        "UPDATE topics SET name = ?, position = ?, status = ? WHERE id = ?",
                        (name[:240], topic_position, status, topic_id),
                    )
                else:
                    topic_id = new_id("topic")
                    connection.execute(
                        """
                        INSERT INTO topics (id, unit_id, name, position, status, needs_review)
                        VALUES (?, ?, ?, ?, ?, 0)
                        """,
                        (topic_id, unit_id, name[:240], topic_position, status),
                    )
                kept_topics.append(topic_id)
                connection.execute("DELETE FROM subtopics WHERE topic_id = ?", (topic_id,))
                for sub_position, subtitle in enumerate(topic.get("subtopics") or []):
                    label = str(subtitle or "").strip()
                    if not label:
                        continue
                    connection.execute(
                        "INSERT INTO subtopics (id, topic_id, name, position) VALUES (?, ?, ?, ?)",
                        (new_id("sub"), topic_id, label[:240], sub_position),
                    )
            if kept_topics:
                placeholders = ",".join("?" for _ in kept_topics)
                connection.execute(
                    f"DELETE FROM topics WHERE unit_id = ? AND id NOT IN ({placeholders})",
                    (unit_id, *kept_topics),
                )
            else:
                connection.execute("DELETE FROM topics WHERE unit_id = ?", (unit_id,))

        if kept_units:
            placeholders = ",".join("?" for _ in kept_units)
            connection.execute(
                f"DELETE FROM units WHERE subject_id = ? AND id NOT IN ({placeholders})",
                (subject_id, *kept_units),
            )
        else:
            connection.execute("DELETE FROM units WHERE subject_id = ?", (subject_id,))

        # A syllabus edit is authoritative: resetting a topic or marking it completed
        # clears the Phase 4.4 revision overlay for that topic.
        connection.execute(
            """
            UPDATE topic_progress
               SET needs_revision = 0, updated_at = ?
             WHERE subject_id = ?
               AND needs_revision = 1
               AND topic_id IN (
                   SELECT t.id FROM topics t
                     JOIN units u ON u.id = t.unit_id
                    WHERE u.subject_id = ? AND t.status IN ('not-started', 'completed')
               )
            """,
            (now_iso(), subject_id, subject_id),
        )

        connection.execute("UPDATE documents SET updated_at = ? WHERE id = ?", (now_iso(), document["id"]))
        connection.execute("UPDATE subjects SET updated_at = ? WHERE id = ?", (now_iso(), subject_id))
    return load_units(subject_id)


# --------------------------------------------------------------------------- #
# Combined payloads
# --------------------------------------------------------------------------- #


def subject_payload(subject_id: str) -> dict[str, Any] | None:
    subject = query_one("SELECT * FROM subjects WHERE id = ?", (subject_id,))
    if not subject:
        return None
    document = document_for_subject(subject_id)
    meta = _json_dict(document["meta"]) if document else {}
    if not meta:
        meta = subject_meta(subject)
    units = load_units(subject_id)
    requires_verification = bool(document and document["requires_verification"])
    if any(unit["needsVerification"] or any(t["needsReview"] for t in unit["topics"]) for unit in units):
        requires_verification = True
    return {
        "subject": {
            "id": subject["id"],
            "name": subject["name"],
            "code": subject["code"],
            "semester": subject["semester"],
            "examDate": subject["exam_date"],
            "discipline": subject["discipline"],
            "source": "syllabus",
            "documentId": document["id"] if document else None,
            "createdAt": subject["created_at"],
            "updatedAt": subject["updated_at"],
        },
        "document": document_payload(document),
        "units": units,
        "objectives": _json_list(meta.get("objectives")),
        "outcomes": _json_list(meta.get("outcomes")),
        "referenceBooks": _json_list(meta.get("referenceBooks")),
        "notes": _json_list(meta.get("notes")),
        "requiresVerification": requires_verification,
    }


def all_subject_payloads(user_id: str | None = None) -> list[dict[str, Any]]:
    if user_id:
        subjects = query_all("SELECT id FROM subjects WHERE user_id = ? ORDER BY created_at DESC", (user_id,))
    else:
        subjects = query_all("SELECT id FROM subjects ORDER BY created_at DESC")
    payloads: list[dict[str, Any]] = []
    for row in subjects:
        payload = subject_payload(row["id"])
        if payload:
            payloads.append(payload)
    return payloads
