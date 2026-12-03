"""Previous year question paper endpoints: upload, library, analysis and review."""

from __future__ import annotations

from flask import Blueprint, g, jsonify, request, send_file

from auth import login_required
from database.db import query_one
from errors import DuplicateUpload, NotFound, ServiceError, ValidationError
from models import pyq as pyq_model
from models import subject as subject_model
from services import pyq_service

bp = Blueprint("pyq", __name__, url_prefix="/api/pyq")

YEAR_MIN = 1950
YEAR_MAX = 2100


def _year(value: object, *, required: bool) -> int | None:
    raw = str(value or "").strip()
    if not raw:
        if required:
            raise ValidationError(
                "Enter the examination year, for example 2024. It keeps the papers of each "
                "year together in the analysis."
            )
        return None
    try:
        year = int(raw)
    except ValueError:
        raise ValidationError(
            "The examination year must be a four-digit year, such as 2024."
        ) from None
    if not YEAR_MIN <= year <= YEAR_MAX:
        raise ValidationError(
            f"The examination year must be between {YEAR_MIN} and {YEAR_MAX}."
        )
    return year


def _int_arg(name: str) -> int | None:
    raw = (request.args.get(name) or "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        raise ValidationError(f"The {name} filter must be a number.") from None


def _require_paper(paper_id: str, user_id: str | None = None) -> dict:
    row = pyq_model.get_paper(paper_id)
    if not row:
        raise NotFound("That question paper no longer exists. Refresh the library.")
    if user_id and not subject_model.get_subject_for_user(row["subject_id"], user_id):
        raise NotFound("That question paper no longer exists. Refresh the library.")
    return row


@login_required
@bp.post("/papers")
def upload_paper():
    user_id = g.current_user["id"]
    subject_id = (request.form.get("subject_id") or "").strip()
    if not subject_id:
        raise ValidationError("Choose the subject this paper belongs to.")
    subject = subject_model.get_subject_for_user(subject_id, user_id)
    if not subject:
        raise NotFound(
            "That subject no longer exists. Refresh the page and choose a subject again."
        )

    year = _year(request.form.get("exam_year"), required=True)
    assert year is not None
    exam_term = (request.form.get("exam_term") or "").strip()[:80]

    upload = request.files.get("file")
    if upload is None or not upload.filename:
        raise ValidationError("Attach the previous year question paper as a PDF.")

    pyq_service.classify(upload.filename, upload.mimetype)
    original_name = pyq_service.display_name(upload.filename)

    tmp, size = pyq_service.read_upload(upload)
    stored_name: str | None = None
    try:
        digest = pyq_service.sha256_of(tmp)
        if pyq_model.paper_by_sha(subject_id, digest):
            raise DuplicateUpload(
                "This paper is already in your library for this subject. Open it from the "
                "list instead of uploading it again."
            )

        stored_name = pyq_service.store(tmp, subject_id)
        tmp = None
        path = pyq_service.stored_path(subject_id, stored_name)

        try:
            paper_text = pyq_service.extract(path)
        except ServiceError as error:
            # The file itself was accepted: keep it with a failed record so the
            # student can read the message, open the original or delete it.
            row = pyq_model.create_paper(
                subject_id=subject_id,
                original_name=original_name,
                stored_name=stored_name,
                size=size,
                sha256=digest,
                exam_year=year,
                exam_term=exam_term,
                status="failed",
                message="This paper could not be read.",
                error_code=error.code,
                error_message=error.message,
            )
            return jsonify(pyq_model.paper_payload(row)), 201

        questions = pyq_service.extract_questions(paper_text)
        if not questions:
            row = pyq_model.create_paper(
                subject_id=subject_id,
                original_name=original_name,
                stored_name=stored_name,
                size=size,
                sha256=digest,
                exam_year=year,
                exam_term=exam_term,
                page_count=paper_text.page_count,
                status="failed",
                message="No numbered questions were recognised in this paper.",
                error_code="no_questions_found",
                error_message=(
                    pyq_service.diagnostics(paper_text)
                    + " Check that questions are numbered or lettered (for example 1, "
                    "11 (a) or 12 (b) (ii)), then delete this record and upload "
                    "a corrected copy."
                ),
                text_chars=len(paper_text.text),
                warnings=paper_text.warnings,
            )
            return jsonify(pyq_model.paper_payload(row)), 201

        mappings = pyq_service.map_questions(subject_id, questions)
        rows = pyq_service.question_rows(questions, mappings)
        row = pyq_model.create_paper(
            subject_id=subject_id,
            original_name=original_name,
            stored_name=stored_name,
            size=size,
            sha256=digest,
            exam_year=year,
            exam_term=exam_term,
            page_count=paper_text.page_count,
            status="ready",
            message=(
                f"{len(rows)} question(s) read from {paper_text.page_count} page(s)."
            ),
            text_chars=len(paper_text.text),
            question_count=len(rows),
            warnings=paper_text.warnings,
        )
        try:
            pyq_model.create_questions(row["id"], subject_id, rows)
        except Exception:
            pyq_model.delete_paper(row["id"])
            raise
        pyq_service.rebuild_groups(subject_id)
        return jsonify(pyq_model.paper_payload(row)), 201
    except Exception:
        if stored_name:
            pyq_service.remove_file(subject_id, stored_name)
        raise
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


@login_required
@bp.get("/papers")
def list_papers():
    user_id = g.current_user["id"]
    subject_id = (
        request.args.get("subjectId") or request.args.get("subject_id") or ""
    ).strip()
    if subject_id and not subject_model.get_subject_for_user(subject_id, user_id):
        raise NotFound("That subject no longer exists. Refresh the page.")
    year = _year(request.args.get("year"), required=False)
    rows = pyq_model.list_papers(subject_id=subject_id, year=year, user_id=user_id)
    return jsonify({"papers": [pyq_model.paper_payload(row) for row in rows]})


@login_required
@bp.get("/papers/<paper_id>")
def get_paper(paper_id: str):
    row = _require_paper(paper_id, g.current_user["id"])
    payload = pyq_model.paper_payload(row)
    assert payload is not None
    payload["questions"] = [
        pyq_model.question_payload(question)
        for question in pyq_model.list_questions(
            paper_id=paper_id, limit=pyq_model.MAX_QUESTIONS
        )
    ]
    return jsonify(payload)


@login_required
@bp.get("/papers/<paper_id>/questions")
def paper_questions(paper_id: str):
    _require_paper(paper_id, g.current_user["id"])
    rows = pyq_model.list_questions(paper_id=paper_id, limit=pyq_model.MAX_QUESTIONS)
    return jsonify({"questions": [pyq_model.question_payload(row) for row in rows]})


@login_required
@bp.get("/papers/<paper_id>/file")
def paper_file(paper_id: str):
    row = _require_paper(paper_id, g.current_user["id"])
    path = pyq_service.stored_path(row["subject_id"], row["stored_name"])
    if not path.exists():
        raise NotFound("The stored file for this paper is missing. Upload it again.")
    download = str(request.args.get("download") or "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    return send_file(
        path,
        mimetype="application/pdf",
        as_attachment=download,
        download_name=row["original_name"],
        max_age=0,
    )


@login_required
@bp.delete("/papers/<paper_id>")
def delete_paper(paper_id: str):
    row = _require_paper(paper_id, g.current_user["id"])
    pyq_model.delete_paper(paper_id)
    pyq_service.remove_file(row["subject_id"], row["stored_name"])
    pyq_service.rebuild_groups(row["subject_id"])
    return jsonify({"ok": True, "id": paper_id})


@login_required
@bp.get("/questions")
def list_questions():
    user_id = g.current_user["id"]
    subject_id = (
        request.args.get("subjectId") or request.args.get("subject_id") or ""
    ).strip()
    paper_id = (
        request.args.get("paperId") or request.args.get("paper_id") or ""
    ).strip()
    if subject_id and not subject_model.get_subject_for_user(subject_id, user_id):
        raise NotFound("That subject no longer exists. Refresh the page.")
    if not subject_id and not paper_id:
        raise ValidationError(
            "Choose a subject before browsing questions, so the list stays focused."
        )
    year = _year(request.args.get("year"), required=False)

    marks_raw = (request.args.get("marks") or "").strip().lower()
    missing_marks = marks_raw == "missing"
    marks = None
    if marks_raw and not missing_marks:
        try:
            marks = int(marks_raw)
        except ValueError:
            raise ValidationError(
                "The marks filter must be a number, or 'missing' for questions without marks."
            ) from None
        if not 1 <= marks <= 100:
            raise ValidationError("The marks filter must be between 1 and 100.")

    review = (request.args.get("review") or "").strip().lower()
    if review not in {"", "all", "needs", "unmapped"}:
        raise ValidationError("The review filter must be needs, unmapped or all.")

    rows = pyq_model.list_questions(
        subject_id=subject_id,
        paper_id=paper_id,
        user_id=user_id,
        year=year,
        marks=marks,
        missing_marks=missing_marks,
        unit_id=(request.args.get("unitId") or "").strip(),
        topic_id=(request.args.get("topicId") or "").strip(),
        query=(request.args.get("query") or "").strip()[:200],
        review_only=review == "needs",
        unmapped_only=review == "unmapped",
        limit=pyq_model.MAX_QUESTIONS,
    )
    return jsonify({"questions": [pyq_model.question_payload(row) for row in rows]})


@login_required
@bp.patch("/questions/<question_id>")
def update_question(question_id: str):
    user_id = g.current_user["id"]
    row = pyq_model.get_question(question_id)
    if not row or not subject_model.get_subject_for_user(row["subject_id"], user_id):
        raise NotFound("That question no longer exists. Refresh the paper.")
    body = request.get_json(silent=True) or {}
    subject_id = row["subject_id"]
    updates: dict[str, object] = {}

    if "text" in body:
        text = " ".join(str(body.get("text") or "").split())[:4000]
        if len(text) < 4:
            raise ValidationError("The question text cannot be empty.")
        updates["text"] = text

    if "marks" in body:
        raw = body.get("marks")
        if raw is None or str(raw).strip() == "":
            updates["marks"] = None
        else:
            try:
                marks = int(raw)
            except (TypeError, ValueError):
                raise ValidationError(
                    "Marks must be a whole number, for example 5, or left empty."
                ) from None
            if not 1 <= marks <= 100:
                raise ValidationError("Marks must be between 1 and 100.")
            updates["marks"] = marks

    if "unitId" in body:
        unit_id = str(body.get("unitId") or "").strip()
        if unit_id:
            unit = query_one(
                "SELECT id, unit_number, title FROM units WHERE id = ? AND subject_id = ?",
                (unit_id, subject_id),
            )
            if not unit:
                raise ValidationError("That unit does not belong to this paper's subject.")
            updates["unit_id"] = unit["id"]
            updates["unit_number"] = unit["unit_number"]
            updates["unit_title"] = unit["title"]
            if row["topic_id"] and "topicId" not in body:
                still_there = query_one(
                    "SELECT id FROM topics WHERE id = ? AND unit_id = ?",
                    (row["topic_id"], unit["id"]),
                )
                if not still_there:
                    updates["topic_id"] = None
                    updates["topic_name"] = ""
        else:
            updates["unit_id"] = None
            updates["unit_number"] = None
            updates["unit_title"] = ""
            if "topicId" not in body:
                updates["topic_id"] = None
                updates["topic_name"] = ""

    if "topicId" in body:
        topic_id = str(body.get("topicId") or "").strip()
        if topic_id:
            topic = query_one(
                """
                SELECT t.id, t.name, u.id AS unit_id, u.unit_number, u.title AS unit_title
                  FROM topics t
                  JOIN units u ON u.id = t.unit_id
                 WHERE t.id = ? AND u.subject_id = ?
                """,
                (topic_id, subject_id),
            )
            if not topic:
                raise ValidationError(
                    "That topic does not belong to this paper's subject syllabus."
                )
            updates["topic_id"] = topic["id"]
            updates["topic_name"] = topic["name"]
            updates["unit_id"] = topic["unit_id"]
            updates["unit_number"] = topic["unit_number"]
            updates["unit_title"] = topic["unit_title"]
        else:
            updates["topic_id"] = None
            updates["topic_name"] = ""

    if "needsReview" in body:
        updates["needs_review"] = 1 if body.get("needsReview") else 0
        if not body.get("needsReview"):
            updates["review_reason"] = ""

    # A manual correction is authoritative: clear the matching review flag.
    if updates.get("marks") is not None and row["review_reason"] == "marks_missing":
        updates.setdefault("needs_review", 0)
        updates.setdefault("review_reason", "")
    if updates.get("topic_id") and row["review_reason"] == "unmapped":
        updates["mapping_confidence"] = 1.0
        updates.setdefault("needs_review", 0)
        updates.setdefault("review_reason", "")

    if not updates:
        raise ValidationError(
            "Send a correction to the question text, marks, unit or topic."
        )

    updated = pyq_model.update_question(question_id, **updates)
    pyq_service.rebuild_groups(subject_id)
    return jsonify(pyq_model.question_payload(updated))


@login_required
@bp.get("/groups")
def list_groups():
    user_id = g.current_user["id"]
    subject_id = (
        request.args.get("subjectId") or request.args.get("subject_id") or ""
    ).strip()
    if not subject_id:
        raise ValidationError("Choose a subject to see its repeated questions.")
    if not subject_model.get_subject_for_user(subject_id, user_id):
        raise NotFound("That subject no longer exists. Refresh the page.")
    return jsonify({"groups": pyq_model.list_groups(subject_id)})


@login_required
@bp.patch("/groups/<group_id>")
def review_group(group_id: str):
    user_id = g.current_user["id"]
    group = pyq_model.get_group(group_id)
    if not group or not subject_model.get_subject_for_user(group["subject_id"], user_id):
        raise NotFound("That repeated question group no longer exists. Refresh the list.")
    body = request.get_json(silent=True) or {}
    state = str(body.get("reviewState") or "").strip().lower()
    if state not in pyq_model.REVIEW_STATES:
        raise ValidationError(
            "The review state must be confirmed, dismissed or unreviewed."
        )
    pyq_model.update_group(group_id, review_state=state)
    payload = pyq_model.get_group_payload(group_id)
    return jsonify(payload)


@login_required
@bp.get("/analysis")
def get_analysis():
    user_id = g.current_user["id"]
    subject_id = (
        request.args.get("subjectId") or request.args.get("subject_id") or ""
    ).strip()
    if not subject_id:
        raise ValidationError("Choose a subject to see its PYQ analysis.")
    if not subject_model.get_subject_for_user(subject_id, user_id):
        raise NotFound("That subject no longer exists. Refresh the page.")
    return jsonify(pyq_service.analysis(subject_id))
