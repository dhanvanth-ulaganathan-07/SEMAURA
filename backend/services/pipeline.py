"""Background syllabus processing: extract, parse, validate, persist.

The upload request returns as soon as the file is stored, then this pipeline
updates the document row at each stage so the browser can show real progress.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

from config import UPLOAD_DIR
from errors import ServiceError
from models import subject as subject_model
from models import syllabus as syllabus_model
from services import pdf_service, syllabus_parser, validation_service

logger = logging.getLogger("semaura.pipeline")


def document_path(document: dict[str, Any]) -> Path:
    return UPLOAD_DIR / document["subject_id"] / document["stored_name"]


def start(document_id: str) -> None:
    thread = threading.Thread(
        target=run,
        args=(document_id,),
        name=f"semaura-parse-{document_id}",
        daemon=True,
    )
    thread.start()


def _fail(document_id: str, stage: int, code: str, message: str) -> None:
    syllabus_model.update_document(
        document_id,
        status="failed",
        stage=max(2, min(5, stage)),
        message="Syllabus processing stopped.",
        error_code=code,
        error_message=message,
    )


def run(document_id: str) -> None:
    document = syllabus_model.get_document(document_id)
    if not document or document["status"] == "ready":
        return
    subject = subject_model.get_subject(document["subject_id"])
    if not subject:
        return

    path = document_path(document)
    stage = 2
    try:
        syllabus_model.update_document(
            document_id,
            status="processing",
            stage=2,
            message="Opening the PDF and extracting text page by page.",
            error_code=None,
            error_message=None,
        )
        extraction = pdf_service.extract(path)
        warnings = list(extraction.warnings)

        stage = 3
        syllabus_model.update_document(
            document_id,
            stage=3,
            message="Detecting unit headings, topics and subtopics.",
            page_count=extraction.page_count,
            needs_ocr=extraction.needs_ocr,
            ocr_used=extraction.ocr_used,
            text_chars=len(extraction.text),
        )
        result = syllabus_parser.parse(extraction.text, document["filename"])
        warnings.extend(result["warnings"])

        stage = 4
        syllabus_model.update_document(
            document_id,
            stage=4,
            message="Validating units and topics against the document text.",
            parser=result["parser"],
        )
        fallback_name = subject["name"] if subject["name_source"] == "user" else ""
        validated = validation_service.validate_parsed(
            result["parsed"],
            extraction.text,
            fallback_name=fallback_name,
            filename=document["filename"],
        )
        warnings.extend(validated["warnings"])

        stage = 5
        syllabus_model.update_document(
            document_id,
            stage=5,
            message="Saving the structure and running the final check.",
        )

        updates: dict[str, Any] = {}
        if subject["name_source"] != "user" and validated["subject"]:
            updates["name"] = validated["subject"]
            updates["discipline"] = subject_model.discipline_for(validated["subject"])
        if not subject["code"] and validated["subject_code"]:
            updates["code"] = validated["subject_code"]
        if updates:
            subject_model.update_subject(subject["id"], **updates)

        syllabus_model.replace_units(subject["id"], document_id, validated["units"])
        syllabus_model.update_document(
            document_id,
            status="ready",
            stage=5,
            message="Syllabus verified and ready to study.",
            parser=result["parser"],
            warnings=warnings,
            requires_verification=validated["requires_verification"],
            ocr_used=extraction.ocr_used,
            needs_ocr=extraction.needs_ocr,
            error_code=None,
            error_message=None,
            meta={
                "objectives": validated["objectives"],
                "outcomes": validated["outcomes"],
                "referenceBooks": validated["reference_books"],
                "notes": [],
                "extractedName": validated["subject"],
            },
        )
        logger.info(
            "Parsed syllabus %s with %s (%s units)",
            document_id,
            result["parser"],
            len(validated["units"]),
        )
    except ServiceError as exc:
        logger.warning("Syllabus %s failed: %s", document_id, exc.message)
        _fail(document_id, stage, exc.code, exc.message)
    except Exception:
        logger.exception("Unexpected failure while processing syllabus %s", document_id)
        _fail(
            document_id,
            stage,
            "processing_failed",
            "Something went wrong while reading this PDF. Upload the file again to retry.",
        )
