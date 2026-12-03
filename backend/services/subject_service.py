"""Global subject management: usage counts and safe, complete deletion.

Deleting a subject removes everything that belongs to it across every phase:
syllabus units and topics, uploaded syllabus documents, study materials, PYQ
papers and questions, question-bank entries, practice sets, sessions, answers
and results, plus the Phase 3 generated answers and conversations that already
cascade in SQLite.

The database delete is one transaction, so it either removes everything or
nothing. Uploaded files are resolved and validated before anything is deleted,
and are removed only after the database commit. A file that cannot be removed is
reported back; it never makes the database half-empty.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from config import MATERIAL_DIR, PYQ_DIR, UPLOAD_DIR
from database.db import query_all, query_one, transaction
from errors import NotFound
from models import subject as subject_model

SAFE_FOLDER = re.compile(r"[A-Za-z0-9_-]{1,100}")
SAFE_STORED = re.compile(r"[A-Za-z0-9._-]{1,120}")

BASES = (
    ("materials", MATERIAL_DIR),
    ("pyq", PYQ_DIR),
    ("syllabus", UPLOAD_DIR),
)

_COUNT_SQL = """
SELECT
    (SELECT COUNT(*) FROM units WHERE subject_id = ?) AS units,
    (SELECT COUNT(*) FROM topics t JOIN units u ON u.id = t.unit_id
      WHERE u.subject_id = ?) AS topics,
    (SELECT COUNT(*) FROM subtopics s JOIN topics t ON t.id = s.topic_id
      JOIN units u ON u.id = t.unit_id WHERE u.subject_id = ?) AS subtopics,
    (SELECT COUNT(*) FROM documents WHERE subject_id = ?) AS documents,
    (SELECT COUNT(*) FROM study_materials WHERE subject_id = ?) AS materials,
    (SELECT COUNT(*) FROM pyq_papers WHERE subject_id = ?) AS papers,
    (SELECT COUNT(*) FROM pyq_questions WHERE subject_id = ?) AS pyq_questions,
    (SELECT COUNT(*) FROM question_bank WHERE subject_id = ?) AS questions,
    (SELECT COUNT(*) FROM practice_sets WHERE subject_id = ?) AS practice_sets,
    (SELECT COUNT(*) FROM practice_sessions WHERE subject_id = ?) AS practice_sessions,
    (SELECT COUNT(*) FROM practice_answers a JOIN practice_sessions s
      ON s.id = a.session_id WHERE s.subject_id = ?) AS answers,
    (SELECT COUNT(*) FROM practice_results WHERE subject_id = ?) AS results,
    (SELECT COUNT(*) FROM saved_answers WHERE subject_id = ?) AS saved_answers,
    (SELECT COUNT(*) FROM chat_sessions WHERE subject_id = ?) AS chat_sessions,
    (SELECT COUNT(*) FROM generated_content WHERE subject_id = ?) AS generated,
    (SELECT COUNT(*) FROM topic_progress WHERE subject_id = ?) AS progress_topics,
    (SELECT COUNT(*) FROM study_activities WHERE subject_id = ?) AS study_activities,
    (SELECT COUNT(*) FROM exam_plans WHERE subject_id = ?) AS exam_plans
"""


def counts(subject_id: str) -> dict[str, Any]:
    """Everything the confirmation dialog must show before a destructive delete."""
    row = query_one(_COUNT_SQL, (subject_id,) * 18)
    assert row is not None
    return {
        "subjectId": subject_id,
        "units": row["units"],
        "topics": row["topics"],
        "subtopics": row["subtopics"],
        "documents": row["documents"],
        "materials": row["materials"],
        "papers": row["papers"],
        "pyqQuestions": row["pyq_questions"],
        "questions": row["questions"],
        "practiceSets": row["practice_sets"],
        "practiceSessions": row["practice_sessions"],
        "answers": row["answers"],
        "results": row["results"],
        "savedAnswers": row["saved_answers"],
        "chatSessions": row["chat_sessions"],
        "generated": row["generated"],
        "progressTopics": row["progress_topics"],
        "studyActivities": row["study_activities"],
        "examPlans": row["exam_plans"],
        "files": row["documents"] + row["materials"] + row["papers"],
    }


def _file(base: Path, subject_id: str, stored_name: str) -> Path | None:
    """Resolve one stored upload, refusing any path outside its upload folder."""
    if not SAFE_FOLDER.fullmatch(subject_id or ""):
        return None
    if not SAFE_STORED.fullmatch(stored_name or ""):
        return None
    root = base.resolve()
    candidate = (base / subject_id / stored_name).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def _targets(subject_id: str) -> list[tuple[str, Path]]:
    """Every upload owned by this subject, validated before deletion starts."""
    found: dict[str, tuple[str, Path]] = {}

    def collect(kind: str, base: Path, rows: list[dict[str, Any]]) -> None:
        for row in rows:
            path = _file(base, row["subject_id"], row["stored_name"])
            if path is not None:
                found[str(path)] = (kind, path)

    collect(
        "materials",
        MATERIAL_DIR,
        query_all(
            "SELECT subject_id, stored_name FROM study_materials WHERE subject_id = ?",
            (subject_id,),
        ),
    )
    collect(
        "pyq",
        PYQ_DIR,
        query_all(
            "SELECT subject_id, stored_name FROM pyq_papers WHERE subject_id = ?",
            (subject_id,),
        ),
    )
    collect(
        "syllabus",
        UPLOAD_DIR,
        query_all(
            "SELECT subject_id, stored_name FROM documents WHERE subject_id = ?",
            (subject_id,),
        ),
    )
    return list(found.values())


def _remove_files(targets: list[tuple[str, Path]]) -> tuple[int, list[str]]:
    removed = 0
    failed: list[str] = []
    for _, path in targets:
        try:
            if path.exists():
                path.unlink()
                removed += 1
        except OSError:
            failed.append(path.name)
    return removed, failed


def _remove_folders(subject_id: str) -> None:
    if not SAFE_FOLDER.fullmatch(subject_id or ""):
        return
    for _, base in BASES:
        folder = (base / subject_id).resolve()
        try:
            folder.relative_to(base.resolve())
        except ValueError:
            continue
        if folder.exists():
            shutil.rmtree(folder, ignore_errors=True)


def delete_subject(subject_id: str) -> dict[str, Any]:
    subject = subject_model.get_subject(subject_id)
    if not subject:
        raise NotFound("That subject no longer exists. Refresh the subject library.")

    before = counts(subject_id)
    targets = _targets(subject_id)

    with transaction() as connection:
        # One statement, one transaction: every dependent row is removed by the
        # foreign keys declared with ON DELETE CASCADE in database/db.py.
        cursor = connection.execute("DELETE FROM subjects WHERE id = ?", (subject_id,))
        if cursor.rowcount == 0:
            raise NotFound("That subject no longer exists. Refresh the subject library.")
        # The cascade must leave nothing behind. A leftover row is not silently
        # reported as a successful deletion.
        left = connection.execute(
            """
            SELECT (SELECT COUNT(*) FROM units WHERE subject_id = ?)
                 + (SELECT COUNT(*) FROM topic_progress WHERE subject_id = ?)
                 + (SELECT COUNT(*) FROM study_activities WHERE subject_id = ?)
                 + (SELECT COUNT(*) FROM exam_plans WHERE subject_id = ?) AS remaining
            """,
            (subject_id,) * 4,
        ).fetchone()
        if left and int(left["remaining"]) > 0:
            raise RuntimeError(
                "The syllabus units of this subject could not be deleted."
            )

    removed, failed = _remove_files(targets)
    _remove_folders(subject_id)

    return {
        "ok": True,
        "subjectId": subject_id,
        "subjectName": subject["name"],
        "counts": before,
        "filesRemoved": removed,
        "filesFailed": failed,
        "message": (
            f"“{subject['name']}” and its syllabus, study materials, PYQ papers, "
            "question-bank records and practice data were deleted."
            if not failed
            else f"“{subject['name']}” was deleted from the database, but "
            f"{len(failed)} uploaded file(s) could not be removed from disk."
        ),
    }
