"""Syllabus endpoints: upload/replace, status polling, reading and edits."""

from __future__ import annotations

from flask import Blueprint, g, jsonify, request

from auth import login_required

from errors import DuplicateUpload, NotFound, ValidationError
from models import subject as subject_model
from models import syllabus as syllabus_model
from routes.common import optional_date, read_syllabus_upload, remove_stored_file, store_upload
from services import pdf_service, pipeline
from services import validation_service

bp = Blueprint("syllabus", __name__, url_prefix="/api")


@login_required
@bp.post("/syllabus/upload")
def upload_syllabus():
    subject_id = (request.form.get("subject_id") or "").strip()
    if not subject_id:
        raise ValidationError("Choose the subject this syllabus belongs to.")
    subject = subject_model.get_subject_for_user(subject_id, g.current_user["id"])
    if not subject:
        raise NotFound("That subject no longer exists.")

    replace = str(request.form.get("replace") or "").strip().lower() in {"1", "true", "yes"}
    tmp, filename, size = read_syllabus_upload()
    try:
        page_count = pdf_service.probe(tmp)
        digest = pdf_service.sha256_of(tmp)

        existing = syllabus_model.document_for_subject(subject_id)
        if existing and existing["sha256"] == digest and existing["status"] != "failed" and not replace:
            raise DuplicateUpload(
                "This exact syllabus is already attached to this subject.",
                details={"subjectId": subject_id, "documentId": existing["id"]},
            )

        stored_name = store_upload(subject_id, tmp)
        tmp = None

        if existing:
            remove_stored_file(subject_id, existing["stored_name"])
            syllabus_model.delete_document(existing["id"])

        document = syllabus_model.create_document(
            subject_id=subject_id,
            filename=filename,
            stored_name=stored_name,
            size=size,
            sha256=digest,
            page_count=page_count,
        )
        pipeline.start(document["id"])

        payload = syllabus_model.subject_payload(subject_id)
        return jsonify(payload), 202
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


@login_required
@bp.get("/syllabus/status/<document_id>")
def syllabus_status(document_id: str):
    document = syllabus_model.get_document(document_id)
    if not document:
        raise NotFound("That syllabus document no longer exists.")
    subject = subject_model.get_subject_for_user(document["subject_id"], g.current_user["id"])
    if not subject:
        raise NotFound("That syllabus document no longer exists.")
    return jsonify(syllabus_model.status_payload(document_id))


@login_required
@bp.get("/syllabus/<subject_id>")
def get_syllabus(subject_id: str):
    subject = subject_model.get_subject_for_user(subject_id, g.current_user["id"])
    if not subject:
        raise NotFound("That subject no longer exists.")
    payload = syllabus_model.subject_payload(subject_id)
    if not payload:
        raise NotFound("That subject no longer exists.")
    return jsonify(payload)


@login_required
@bp.put("/syllabus/<subject_id>")
def save_syllabus(subject_id: str):
    subject = subject_model.get_subject_for_user(subject_id, g.current_user["id"])
    if not subject:
        raise NotFound("That subject no longer exists.")
    if not syllabus_model.document_for_subject(subject_id):
        raise ValidationError("This subject has no syllabus document to edit. Upload the PDF first.")

    body = request.get_json(silent=True) or {}
    units = validation_service.validate_units_edit(body.get("units"))
    syllabus_model.save_units(subject_id, units)

    document = syllabus_model.document_for_subject(subject_id)
    if document:
        syllabus_model.update_document(
            document["id"],
            message="Syllabus saved from your edits.",
            requires_verification=0,
        )

    payload = syllabus_model.subject_payload(subject_id)
    if not payload:
        raise NotFound("That subject no longer exists.")
    return jsonify(payload)


@login_required
@bp.delete("/syllabus/document/<document_id>")
def delete_document(document_id: str):
    document = syllabus_model.get_document(document_id)
    if not document:
        raise NotFound("That syllabus document no longer exists.")
    subject = subject_model.get_subject_for_user(document["subject_id"], g.current_user["id"])
    if not subject:
        raise NotFound("That syllabus document no longer exists.")
    subject_id = document["subject_id"]
    remove_stored_file(subject_id, document["stored_name"])
    syllabus_model.delete_document(document_id)
    return jsonify({"ok": True, "subjectId": subject_id})
