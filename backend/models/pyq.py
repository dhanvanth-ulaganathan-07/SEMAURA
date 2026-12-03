"""Previous year question papers, their extracted questions and repeat groups."""

from __future__ import annotations

import json
from typing import Any, Iterable

from database.db import execute, query_all, query_one, transaction
from models.subject import new_id, now_iso

PAPER_STATUSES = ("processing", "ready", "failed")
GROUP_KINDS = ("exact", "similar")
REVIEW_STATES = ("unreviewed", "confirmed", "dismissed")
DEFAULT_LIST_LIMIT = 500
MAX_QUESTIONS = 2000

_PAPER_SELECT = """
    SELECT p.*, s.name AS subject_name
      FROM pyq_papers p
      JOIN subjects s ON s.id = p.subject_id
"""

_QUESTION_SELECT = """
    SELECT q.*, p.original_name AS paper_name, p.exam_year AS exam_year,
           p.exam_term AS exam_term
      FROM pyq_questions q
      JOIN pyq_papers p ON p.id = q.paper_id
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


# --------------------------------------------------------------------------- #
# Papers
# --------------------------------------------------------------------------- #

def get_paper(paper_id: str) -> dict[str, Any] | None:
    return query_one(f"{_PAPER_SELECT} WHERE p.id = ?", (paper_id,))


def paper_by_sha(subject_id: str, sha256: str) -> dict[str, Any] | None:
    return query_one(
        f"{_PAPER_SELECT} WHERE p.subject_id = ? AND p.sha256 = ?",
        (subject_id, sha256),
    )


def list_papers(
    *,
    subject_id: str = "",
    year: int | None = None,
    limit: int = DEFAULT_LIST_LIMIT,
    user_id: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if subject_id:
        clauses.append("p.subject_id = ?")
        params.append(subject_id)
    if user_id:
        clauses.append("p.subject_id IN (SELECT id FROM subjects WHERE user_id = ?)")
        params.append(user_id)
    if year:
        clauses.append("p.exam_year = ?")
        params.append(year)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(limit, DEFAULT_LIST_LIMIT)))
    return query_all(
        f"{_PAPER_SELECT}{where} ORDER BY p.exam_year DESC, p.created_at DESC LIMIT ?",
        tuple(params),
    )


def create_paper(
    *,
    subject_id: str,
    original_name: str,
    stored_name: str,
    size: int,
    sha256: str,
    exam_year: int,
    exam_term: str = "",
    page_count: int | None = None,
    status: str = "processing",
    message: str = "",
    error_code: str | None = None,
    error_message: str | None = None,
    text_chars: int = 0,
    question_count: int = 0,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    paper_id = new_id("pyq")
    timestamp = now_iso()
    execute(
        """
        INSERT INTO pyq_papers (
            id, subject_id, original_name, stored_name, size, sha256, exam_year,
            exam_term, page_count, status, message, error_code, error_message,
            text_chars, question_count, warnings, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            paper_id,
            subject_id,
            original_name,
            stored_name,
            size,
            sha256,
            exam_year,
            exam_term[:80],
            page_count,
            status if status in PAPER_STATUSES else "failed",
            message,
            error_code,
            error_message,
            text_chars,
            question_count,
            json.dumps(warnings or []),
            timestamp,
            timestamp,
        ),
    )
    row = get_paper(paper_id)
    assert row is not None
    return row


def update_paper(paper_id: str, **fields: Any) -> dict[str, Any] | None:
    allowed = {
        "original_name",
        "exam_year",
        "exam_term",
        "page_count",
        "status",
        "message",
        "error_code",
        "error_message",
        "text_chars",
        "question_count",
        "warnings",
    }
    updates = {key: value for key, value in fields.items() if key in allowed}
    if not updates:
        return get_paper(paper_id)
    if "warnings" in updates and not isinstance(updates["warnings"], str):
        updates["warnings"] = json.dumps(updates["warnings"])
    updates["updated_at"] = now_iso()
    assignments = ", ".join(f"{key} = ?" for key in updates)
    execute(
        f"UPDATE pyq_papers SET {assignments} WHERE id = ?",
        (*updates.values(), paper_id),
    )
    return get_paper(paper_id)


def delete_paper(paper_id: str) -> dict[str, Any] | None:
    row = get_paper(paper_id)
    if not row:
        return None
    execute("DELETE FROM pyq_papers WHERE id = ?", (paper_id,))
    return row


def paper_payload(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    error = None
    if row["error_code"] or row["error_message"]:
        error = {
            "code": row["error_code"] or "extraction_failed",
            "message": row["error_message"] or "Text could not be read from this paper.",
        }
    return {
        "id": row["id"],
        "subjectId": row["subject_id"],
        "subjectName": row["subject_name"],
        "name": row["original_name"],
        "size": row["size"],
        "examYear": row["exam_year"],
        "examTerm": row["exam_term"],
        "pageCount": row["page_count"],
        "status": row["status"],
        "message": row["message"],
        "error": error,
        "textChars": row["text_chars"],
        "questionCount": row["question_count"],
        "warnings": _warnings(row["warnings"]),
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


# --------------------------------------------------------------------------- #
# Questions
# --------------------------------------------------------------------------- #

def get_question(question_id: str) -> dict[str, Any] | None:
    return query_one(f"{_QUESTION_SELECT} WHERE q.id = ?", (question_id,))


def list_questions(
    *,
    subject_id: str = "",
    paper_id: str = "",
    year: int | None = None,
    marks: int | None = None,
    missing_marks: bool = False,
    unit_id: str = "",
    topic_id: str = "",
    query: str = "",
    review_only: bool = False,
    unmapped_only: bool = False,
    limit: int = DEFAULT_LIST_LIMIT,
    user_id: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if subject_id:
        clauses.append("q.subject_id = ?")
        params.append(subject_id)
    if paper_id:
        clauses.append("q.paper_id = ?")
        params.append(paper_id)
    if user_id:
        clauses.append("q.subject_id IN (SELECT id FROM subjects WHERE user_id = ?)")
        params.append(user_id)
    if year:
        clauses.append("p.exam_year = ?")
        params.append(year)
    if missing_marks:
        clauses.append("q.marks IS NULL")
    elif marks is not None:
        clauses.append("q.marks = ?")
        params.append(marks)
    if unit_id:
        clauses.append("q.unit_id = ?")
        params.append(unit_id)
    if topic_id:
        clauses.append("q.topic_id = ?")
        params.append(topic_id)
    if review_only:
        clauses.append("q.needs_review = 1")
    if unmapped_only:
        clauses.append("q.topic_id IS NULL")
    term = (query or "").strip()[:200]
    if term:
        clauses.append("(q.text LIKE ? ESCAPE '\\' OR q.topic_name LIKE ? ESCAPE '\\')")
        params.extend((_like(term), _like(term)))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(limit, MAX_QUESTIONS)))
    return query_all(
        f"{_QUESTION_SELECT}{where} ORDER BY p.exam_year DESC, q.paper_id, q.position LIMIT ?",
        tuple(params),
    )


def create_questions(paper_id: str, subject_id: str, rows: Iterable[dict[str, Any]]) -> int:
    prepared = list(rows)
    if not prepared:
        return 0
    timestamp = now_iso()
    with transaction() as connection:
        for row in prepared:
            connection.execute(
                """
                INSERT INTO pyq_questions (
                    id, paper_id, subject_id, number, text, marks, section, page,
                    unit_id, unit_number, unit_title, topic_id, topic_name,
                    mapping_confidence, needs_review, review_reason, position,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id("pyqq"),
                    paper_id,
                    subject_id,
                    str(row.get("number") or "")[:16],
                    str(row.get("text") or ""),
                    row.get("marks"),
                    str(row.get("section") or "")[:80],
                    row.get("page"),
                    row.get("unit_id"),
                    row.get("unit_number"),
                    str(row.get("unit_title") or "")[:180],
                    row.get("topic_id"),
                    str(row.get("topic_name") or "")[:240],
                    float(row.get("mapping_confidence") or 0),
                    1 if row.get("needs_review") else 0,
                    str(row.get("review_reason") or "")[:60],
                    int(row.get("position") or 0),
                    timestamp,
                    timestamp,
                ),
            )
    return len(prepared)


def update_question(question_id: str, **fields: Any) -> dict[str, Any] | None:
    allowed = {
        "number",
        "text",
        "marks",
        "section",
        "page",
        "unit_id",
        "unit_number",
        "unit_title",
        "topic_id",
        "topic_name",
        "mapping_confidence",
        "needs_review",
        "review_reason",
        "position",
    }
    updates = {key: value for key, value in fields.items() if key in allowed}
    if not updates:
        return get_question(question_id)
    if "needs_review" in updates:
        updates["needs_review"] = 1 if updates["needs_review"] else 0
    updates["updated_at"] = now_iso()
    assignments = ", ".join(f"{key} = ?" for key in updates)
    execute(
        f"UPDATE pyq_questions SET {assignments} WHERE id = ?",
        (*updates.values(), question_id),
    )
    return get_question(question_id)


def question_payload(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    return {
        "id": row["id"],
        "paperId": row["paper_id"],
        "paperName": row["paper_name"],
        "subjectId": row["subject_id"],
        "number": row["number"],
        "text": row["text"],
        "marks": row["marks"],
        "section": row["section"],
        "page": row["page"],
        "unitId": row["unit_id"],
        "unitNumber": row["unit_number"],
        "unitTitle": row["unit_title"],
        "topicId": row["topic_id"],
        "topicName": row["topic_name"],
        "mappingConfidence": round(float(row["mapping_confidence"] or 0), 3),
        "needsReview": bool(row["needs_review"]),
        "reviewReason": row["review_reason"],
        "examYear": row["exam_year"],
        "examTerm": row["exam_term"],
        "position": row["position"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


# --------------------------------------------------------------------------- #
# Repeated question groups
# --------------------------------------------------------------------------- #

def get_group(group_id: str) -> dict[str, Any] | None:
    return query_one("SELECT * FROM pyq_groups WHERE id = ?", (group_id,))


def update_group(group_id: str, **fields: Any) -> dict[str, Any] | None:
    allowed = {"review_state"}
    updates = {key: value for key, value in fields.items() if key in allowed}
    if not updates:
        return get_group(group_id)
    if updates["review_state"] not in REVIEW_STATES:
        return get_group(group_id)
    updates["updated_at"] = now_iso()
    assignments = ", ".join(f"{key} = ?" for key in updates)
    execute(
        f"UPDATE pyq_groups SET {assignments} WHERE id = ?",
        (*updates.values(), group_id),
    )
    return get_group(group_id)


def list_groups(subject_id: str) -> list[dict[str, Any]]:
    rows = query_all(
        "SELECT * FROM pyq_groups WHERE subject_id = ? ORDER BY created_at",
        (subject_id,),
    )
    if not rows:
        return []
    ids = [row["id"] for row in rows]
    placeholders = ",".join("?" for _ in ids)
    items = query_all(
        f"""
        SELECT i.group_id, i.similarity, q.id AS question_id, q.number, q.text,
               q.marks, q.page, q.section, q.unit_title, q.topic_name,
               p.exam_year, p.original_name AS paper_name
          FROM pyq_group_items i
          JOIN pyq_questions q ON q.id = i.question_id
          JOIN pyq_papers p ON p.id = q.paper_id
         WHERE i.group_id IN ({placeholders})
         ORDER BY p.exam_year, q.position
        """,
        tuple(ids),
    )
    by_group: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        by_group.setdefault(item["group_id"], []).append(item)
    payloads = [group_payload(row, by_group.get(row["id"], [])) for row in rows]
    payloads.sort(key=lambda group: (-group["appearances"], -group["confidence"]))
    return payloads


def get_group_payload(group_id: str) -> dict[str, Any] | None:
    row = get_group(group_id)
    if not row:
        return None
    items = query_all(
        """
        SELECT i.group_id, i.similarity, q.id AS question_id, q.number, q.text,
               q.marks, q.page, q.section, q.unit_title, q.topic_name,
               p.exam_year, p.original_name AS paper_name
          FROM pyq_group_items i
          JOIN pyq_questions q ON q.id = i.question_id
          JOIN pyq_papers p ON p.id = q.paper_id
         WHERE i.group_id = ?
         ORDER BY p.exam_year, q.position
        """,
        (group_id,),
    )
    return group_payload(row, items)


def group_payload(row: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, Any]:
    years = sorted({int(item["exam_year"]) for item in items if item["exam_year"]})
    return {
        "id": row["id"],
        "subjectId": row["subject_id"],
        "kind": row["kind"],
        "label": row["label"],
        "confidence": round(float(row["confidence"] or 0), 3),
        "method": row["method"],
        "marks": row["marks"],
        "unitTitle": row["unit_title"] or "",
        "topicName": row["topic_name"] or "",
        "reviewState": row["review_state"],
        "appearances": len(items),
        "years": years,
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "items": [
            {
                "questionId": item["question_id"],
                "number": item["number"],
                "text": item["text"],
                "marks": item["marks"],
                "page": item["page"],
                "section": item["section"],
                "examYear": item["exam_year"],
                "paperName": item["paper_name"],
                "unitTitle": item["unit_title"],
                "topicName": item["topic_name"],
                "similarity": round(float(item["similarity"] or 1), 3),
            }
            for item in items
        ],
    }


def replace_groups(subject_id: str, groups: list[dict[str, Any]]) -> None:
    """Write recomputed groups, keeping a student's review decisions."""
    timestamp = now_iso()
    with transaction() as connection:
        previous = {
            row["signature"]: row["review_state"]
            for row in connection.execute(
                "SELECT signature, review_state FROM pyq_groups WHERE subject_id = ?",
                (subject_id,),
            )
        }
        connection.execute("DELETE FROM pyq_groups WHERE subject_id = ?", (subject_id,))
        for group in groups:
            group_id = new_id("pyqgrp")
            connection.execute(
                """
                INSERT INTO pyq_groups (
                    id, subject_id, signature, kind, label, confidence, method,
                    unit_title, topic_name, marks, review_state, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    group_id,
                    subject_id,
                    str(group.get("signature") or "")[:32],
                    group.get("kind") if group.get("kind") in GROUP_KINDS else "similar",
                    str(group.get("label") or "")[:600],
                    float(group.get("confidence") or 0),
                    str(group.get("method") or "tf-idf cosine with token overlap")[:120],
                    str(group.get("unit_title") or "")[:180],
                    str(group.get("topic_name") or "")[:240],
                    group.get("marks"),
                    previous.get(str(group.get("signature") or "")[:32], "unreviewed"),
                    timestamp,
                    timestamp,
                ),
            )
            for question_id, similarity in zip(
                group.get("question_ids") or [], group.get("similarities") or []
            ):
                connection.execute(
                    """
                    INSERT OR IGNORE INTO pyq_group_items (group_id, question_id, similarity)
                    VALUES (?, ?, ?)
                    """,
                    (group_id, question_id, float(similarity or 1)),
                )
