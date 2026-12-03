"""Shared upload handling for the API routes."""

from __future__ import annotations

import re
import shutil
import uuid
from pathlib import Path

from flask import request

from config import MAX_UPLOAD_BYTES, MAX_UPLOAD_MB, UPLOAD_DIR
from errors import InvalidPdf, PayloadTooLarge, ValidationError
from services import pdf_service

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CLIENT_RE = re.compile(r"^[A-Za-z0-9._:-]{6,100}$")


def client_id_required() -> str:
    """Identify the browser that owns a conversation or a saved answer.

    The id comes from the frontend's localStorage, never from a request body, so
    one student cannot read another student's saved answers.
    """
    value = (request.headers.get("X-SEMAURA-CLIENT") or "").strip()
    if not value:
        raise ValidationError(
            "The study workspace could not identify this browser. Reload the page and try again."
        )
    if not CLIENT_RE.fullmatch(value):
        raise ValidationError(
            "The study client identifier is not valid. Clear this site's storage and reload."
        )
    return value


def read_syllabus_upload(field: str = "syllabus") -> tuple[Path, str, int]:
    """Validate the uploaded syllabus and save it to the incoming folder."""
    upload = request.files.get(field)
    if upload is None or not upload.filename:
        raise ValidationError(
            "Attach your syllabus PDF. It is the only file SEMAURA needs to build the syllabus."
        )

    filename = Path(upload.filename).name.strip()[:200] or "syllabus.pdf"
    if not filename.lower().endswith(".pdf"):
        raise ValidationError(
            "Only PDF files are accepted. Export your syllabus as a PDF and upload it again."
        )

    incoming = UPLOAD_DIR / "_incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    tmp = incoming / f"{uuid.uuid4().hex}.pdf"

    try:
        upload.save(str(tmp))
    except Exception as exc:  # disk full, permissions, interrupted browser upload
        tmp.unlink(missing_ok=True)
        raise ValidationError(
            "The upload could not be written to disk. Check the server's free space and retry."
        ) from exc

    size = tmp.stat().st_size
    if size == 0:
        tmp.unlink(missing_ok=True)
        raise ValidationError(
            "That file is empty. Export the syllabus again and upload the full document."
        )
    if size > MAX_UPLOAD_BYTES:
        tmp.unlink(missing_ok=True)
        raise PayloadTooLarge(
            f"That file is {size / (1024 * 1024):.1f} MB. The limit is {MAX_UPLOAD_MB} MB — "
            "upload the syllabus section on its own."
        )
    if not pdf_service.looks_like_pdf(tmp):
        tmp.unlink(missing_ok=True)
        raise InvalidPdf(
            "That file is not a valid PDF. It may have a .pdf name but different contents — "
            "export or re-download it and try again."
        )

    return tmp, filename, size


def store_upload(subject_id: str, tmp: Path) -> str:
    """Move an incoming file into the subject's private upload folder."""
    target_dir = UPLOAD_DIR / subject_id
    target_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}.pdf"
    shutil.move(str(tmp), str(target_dir / stored_name))
    return stored_name


def remove_stored_file(subject_id: str, stored_name: str) -> None:
    try:
        (UPLOAD_DIR / subject_id / stored_name).unlink(missing_ok=True)
    except OSError:
        pass


def optional_date(value: object, field: str) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if not DATE_RE.fullmatch(text):
        raise ValidationError(f"{field} must use the YYYY-MM-DD format.")
    return text
