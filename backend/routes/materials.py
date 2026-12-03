"""Study material endpoints: upload, library, preview, rename and delete."""

from __future__ import annotations

from flask import Blueprint, g, jsonify, request, send_file

from auth import login_required
from config import MATERIAL_PREVIEW_CHARS
from database.db import query_one
from errors import NotFound, ServiceError, ValidationError
from models import material as material_model
from models import subject as subject_model
from services import material_service

bp = Blueprint("materials", __name__, url_prefix="/api")

PREVIEW_MIN = 500
PREVIEW_MAX = 50_000


def _int_arg(name: str, default: int) -> int:
    raw = (request.args.get(name) or "").strip()
    if not raw:
        return default
    try:
        return max(0, int(raw))
    except ValueError:
        raise ValidationError(f"The {name} value must be a number.") from None


def _require_material(material_id: str, user_id: str | None = None):
    row = material_model.get_material(material_id)
    if not row:
        raise NotFound("That study document no longer exists. Refresh the library.")
    if user_id and not subject_model.get_subject_for_user(row["subject_id"], user_id):
        raise NotFound("That study document no longer exists. Refresh the library.")
    return row


@login_required
@bp.get("/materials")
def list_materials():
    user_id = g.current_user["id"]
    subject_id = (
        request.args.get("subjectId") or request.args.get("subject_id") or ""
    ).strip()
    if subject_id and not subject_model.get_subject_for_user(subject_id, user_id):
        raise NotFound("That subject no longer exists.")
    file_type = (
        request.args.get("fileType") or request.args.get("file_type") or ""
    ).strip().lower()
    if file_type and file_type not in material_model.FILE_TYPES:
        raise ValidationError("The file type filter must be pdf, docx or txt.")
    query = (request.args.get("query") or "").strip()[:200]
    rows = material_model.list_materials(
        subject_id=subject_id,
        file_type=file_type,
        query=query,
        user_id=user_id,
    )
    return jsonify({"materials": [material_model.material_payload(row) for row in rows]})


@login_required
@bp.post("/materials")
def upload_material():
    user_id = g.current_user["id"]
    subject_id = (request.form.get("subject_id") or "").strip()
    if not subject_id:
        raise ValidationError("Choose the subject this document belongs to.")
    subject = subject_model.get_subject_for_user(subject_id, user_id)
    if not subject:
        raise NotFound(
            "That subject no longer exists. Refresh the page and choose a subject again."
        )

    unit_id = (request.form.get("unit_id") or "").strip()
    if unit_id:
        unit = query_one(
            "SELECT id FROM units WHERE id = ? AND subject_id = ?",
            (unit_id, subject_id),
        )
        if not unit:
            raise ValidationError(
                "That unit does not belong to the chosen subject. Choose another unit."
            )

    upload = request.files.get("file")
    if upload is None or not upload.filename:
        raise ValidationError("Attach a PDF, DOCX or TXT document to upload.")

    file_type, mime_type = material_service.classify(upload.filename, upload.mimetype)
    original_name = material_service.safe_name(upload.filename)

    tmp, size = material_service.read_upload(upload, file_type)
    try:
        stored_name = material_service.store(tmp, subject_id, file_type)
        tmp = None
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)

    path = material_service.stored_path(subject_id, stored_name)
    try:
        extraction = material_service.extract(path, file_type)
    except ServiceError as error:
        # The file itself was accepted: keep it with a failed record so the
        # student can read the message, download the original or delete it.
        row = material_model.create_material(
            subject_id=subject_id,
            unit_id=unit_id or None,
            original_name=original_name,
            stored_name=stored_name,
            file_type=file_type,
            mime_type=mime_type,
            size=size,
            page_count=None,
            status="failed",
            message="Text extraction failed.",
            error_code=error.code,
            error_message=error.message,
        )
        return (
            jsonify(
                material_model.material_payload(
                    row, preview_chars=MATERIAL_PREVIEW_CHARS
                )
            ),
            201,
        )

    text = extraction.text.strip()
    if not text:
        row = material_model.create_material(
            subject_id=subject_id,
            unit_id=unit_id or None,
            original_name=original_name,
            stored_name=stored_name,
            file_type=file_type,
            mime_type=mime_type,
            size=size,
            page_count=extraction.page_count,
            status="failed",
            message="No readable text was found in this document.",
            error_code="empty_document",
            error_message=(
                "No readable text was found in this document. The original file was kept, "
                "so you can download it or delete it from the library."
            ),
            warnings=extraction.warnings,
        )
        return (
            jsonify(
                material_model.material_payload(
                    row, preview_chars=MATERIAL_PREVIEW_CHARS
                )
            ),
            201,
        )

    pages = extraction.page_count
    if pages:
        message = f"Text extracted from {pages} {'page' if pages == 1 else 'pages'}."
    else:
        message = "Text extracted from this document."
    row = material_model.create_material(
        subject_id=subject_id,
        unit_id=unit_id or None,
        original_name=original_name,
        stored_name=stored_name,
        file_type=file_type,
        mime_type=mime_type,
        size=size,
        page_count=pages,
        status="ready",
        message=message,
        extracted_text=text,
        warnings=extraction.warnings,
    )
    return (
        jsonify(
            material_model.material_payload(row, preview_chars=MATERIAL_PREVIEW_CHARS)
        ),
        201,
    )


@login_required
@bp.get("/materials/<material_id>")
def get_material(material_id: str):
    row = _require_material(material_id, g.current_user["id"])
    return jsonify(
        material_model.material_payload(row, preview_chars=MATERIAL_PREVIEW_CHARS)
    )


@login_required
@bp.get("/materials/<material_id>/preview")
def preview_material(material_id: str):
    row = _require_material(material_id, g.current_user["id"])
    offset = _int_arg("offset", 0)
    limit = _int_arg("limit", MATERIAL_PREVIEW_CHARS)
    limit = max(PREVIEW_MIN, min(limit, PREVIEW_MAX))
    text = row["extracted_text"] or ""
    chunk, next_offset, has_more = material_service.window(text, offset, limit)
    return jsonify(
        {
            "id": row["id"],
            "text": chunk,
            "offset": max(0, offset),
            "nextOffset": next_offset,
            "hasMore": has_more,
            "totalChars": len(text),
        }
    )


@login_required
@bp.patch("/materials/<material_id>")
def update_material(material_id: str):
    row = _require_material(material_id, g.current_user["id"])
    body = request.get_json(silent=True) or {}
    updates: dict[str, object] = {}

    if "name" in body:
        updates["original_name"] = material_service.display_name(body.get("name"))

    if "unitId" in body:
        unit_id = str(body.get("unitId") or "").strip()
        if unit_id:
            unit = query_one(
                "SELECT id FROM units WHERE id = ? AND subject_id = ?",
                (unit_id, row["subject_id"]),
            )
            if not unit:
                raise ValidationError(
                    "That unit does not belong to this document's subject."
                )
            updates["unit_id"] = unit_id
        else:
            updates["unit_id"] = None

    if not updates:
        raise ValidationError("Send a new name or a unit to update this document.")

    updated = material_model.update_material(material_id, **updates)
    return jsonify(
        material_model.material_payload(updated, preview_chars=MATERIAL_PREVIEW_CHARS)
    )


@login_required
@bp.delete("/materials/<material_id>")
def delete_material(material_id: str):
    row = _require_material(material_id, g.current_user["id"])
    material_model.delete_material(material_id)
    material_service.remove_file(row["subject_id"], row["stored_name"])
    return jsonify({"ok": True, "id": material_id})


@login_required
@bp.get("/materials/<material_id>/file")
def download_material(material_id: str):
    row = _require_material(material_id, g.current_user["id"])
    path = material_service.stored_path(row["subject_id"], row["stored_name"])
    if not path.exists():
        raise NotFound(
            "The stored file for this document is missing. Upload it again."
        )
    download = str(request.args.get("download") or "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    return send_file(
        path,
        mimetype=row["mime_type"] or material_service.mime_for(row["file_type"]),
        as_attachment=download,
        download_name=row["original_name"],
        max_age=0,
    )
