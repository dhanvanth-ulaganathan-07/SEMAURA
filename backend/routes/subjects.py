"""Subject endpoints: create with a syllabus, list, fetch, counts and delete."""

from __future__ import annotations

from flask import Blueprint, g, jsonify, request

from auth import login_required
from errors import NotFound, ValidationError
from models import subject as subject_model
from models import syllabus as syllabus_model
from routes.common import optional_date, read_syllabus_upload, store_upload
from services import pdf_service, pipeline, subject_service
from services import validation_service

bp = Blueprint("subjects", __name__, url_prefix="/api")


@login_required
@bp.get("/subjects")
def list_subjects():
    user_id = g.current_user["id"]
    return jsonify({"subjects": syllabus_model.all_subject_payloads(user_id)})


@login_required
@bp.get("/subjects/<subject_id>")
def get_subject(subject_id: str):
    user_id = g.current_user["id"]
    subject = subject_model.get_subject_for_user(subject_id, user_id)
    if not subject:
        raise NotFound("That subject no longer exists.")
    payload = syllabus_model.subject_payload(subject_id)
    if not payload:
        raise NotFound("That subject no longer exists.")
    return jsonify(payload)


@login_required
@bp.post("/subjects")
def create_subject():
    if "syllabus" not in request.files:
        raise ValidationError(
            "Upload your syllabus PDF to create a subject. SEMAURA reads the units, topics "
            "and exam structure from that file."
        )

    tmp, filename, size = read_syllabus_upload()
    try:
        page_count = pdf_service.probe(tmp)
        digest = pdf_service.sha256_of(tmp)

        form = request.form
        user_name = (form.get("name") or "").strip()[:160]
        display_name = user_name or validation_service.name_from_filename(filename)

        subject = subject_model.create_subject(
            name=display_name,
            code=form.get("code") or "",
            semester=(form.get("semester") or "").strip()[:40],
            exam_date=optional_date(form.get("examDate"), "The exam date"),
            discipline=form.get("discipline") or None,
            name_source="user" if user_name else "filename",
            user_id=g.current_user["id"],
        )

        stored_name = store_upload(subject["id"], tmp)
        tmp = None

        document = syllabus_model.create_document(
            subject_id=subject["id"],
            filename=filename,
            stored_name=stored_name,
            size=size,
            sha256=digest,
            page_count=page_count,
        )
        pipeline.start(document["id"])

        payload = syllabus_model.subject_payload(subject["id"])
        return jsonify(payload), 202
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


@login_required
@bp.get("/subjects/<subject_id>/counts")
def subject_counts(subject_id: str):
    user_id = g.current_user["id"]
    subject = subject_model.get_subject_for_user(subject_id, user_id)
    if not subject:
        raise NotFound("That subject no longer exists. Refresh the subject library.")
    return jsonify(subject_service.counts(subject_id))


@login_required
@bp.delete("/subjects/<subject_id>")
def delete_subject(subject_id: str):
    user_id = g.current_user["id"]
    subject = subject_model.get_subject_for_user(subject_id, user_id)
    if not subject:
        raise NotFound("That subject no longer exists. Refresh the subject library.")
    return jsonify(subject_service.delete_subject(subject_id))