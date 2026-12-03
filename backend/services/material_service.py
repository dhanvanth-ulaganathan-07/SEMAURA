"""Storage and local text extraction for Phase 4.1 study materials.

Nothing here calls an AI provider. PDF pages go through PyMuPDF, DOCX files
through python-docx and TXT files through a UTF-8 decode with documented
fallbacks. Uploads are written under ``uploads/materials/<subject>/`` using a
generated name, so a browser-supplied filename is never used as a path.
"""

from __future__ import annotations

import re
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from config import MATERIAL_DIR, MATERIAL_MAX_TEXT_CHARS, MAX_MATERIAL_BYTES, MAX_MATERIAL_MB
from errors import (
    MaterialExtractionFailed,
    MaterialTooLarge,
    ServiceError,
    UnsupportedMaterial,
    ValidationError,
)
from services import pdf_service

FILE_TYPES = ("pdf", "docx", "txt")
EXTENSION_TYPES = {".pdf": "pdf", ".docx": "docx", ".txt": "txt"}
EXTENSION_FOR = {"pdf": ".pdf", "docx": ".docx", "txt": ".txt"}

# Browsers report several types for the same file, so each format accepts its
# canonical type plus the generic ones. The bytes are verified separately, which
# is what actually decides whether a file is readable.
MIME_TYPES = {
    "pdf": {"application/pdf", "application/x-pdf", "application/octet-stream"},
    "docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/zip",
        "application/octet-stream",
    },
    "txt": {"text/plain", "text/txt", "application/text", "application/octet-stream"},
}

MIME_FOR = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain; charset=utf-8",
}

CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
SAFE_KEY = re.compile(r"[A-Za-z0-9._-]{1,64}")
SAFE_STORED = re.compile(r"[A-Za-z0-9._-]{1,80}")


def mime_for(file_type: str) -> str:
    return MIME_FOR.get(file_type, "application/octet-stream")


def safe_name(raw: str) -> str:
    """Reduce a browser filename to a label that can never act as a path."""
    value = (raw or "").replace("\\", "/").split("/")[-1]
    value = CONTROL_CHARS.sub("", value).strip()
    value = re.sub(r"\s+", " ", value)
    while value.startswith("."):
        value = value[1:]
    if not value:
        return "Untitled document"
    stem, dot, suffix = value.rpartition(".")
    if dot and suffix and len(suffix) <= 8 and suffix.isalnum():
        value = f"{stem[:180]}.{suffix.lower()}" if stem else value[:190]
    else:
        value = value[:190]
    return value or "Untitled document"


def display_name(raw: object) -> str:
    """Validate the name a student types when renaming a document."""
    value = CONTROL_CHARS.sub("", str(raw or "")).strip()
    value = re.sub(r"\s+", " ", value)
    if not value:
        raise ValidationError("The document name cannot be empty.")
    return value[:200]


def classify(filename: str, mimetype: str) -> tuple[str, str]:
    """Return the supported file type for an upload or reject it."""
    suffix = Path(safe_name(filename)).suffix.lower()
    file_type = EXTENSION_TYPES.get(suffix)
    if not file_type:
        raise UnsupportedMaterial(
            "Only PDF, DOCX and TXT documents can be added. Convert this file and upload it again.",
            details={"allowed": list(FILE_TYPES)},
        )
    mime = (mimetype or "").split(";")[0].strip().lower()
    if mime and mime not in MIME_TYPES[file_type]:
        raise UnsupportedMaterial(
            f"This file is named {suffix} but the browser reported {mime}. "
            "Export it again in its original application and upload the result.",
            details={"fileType": file_type, "mimeType": mime},
        )
    return file_type, mime


def subject_key(subject_id: str) -> str:
    value = (subject_id or "").strip()
    if not SAFE_KEY.fullmatch(value):
        raise ValidationError("That subject identifier is not valid.")
    return value


def content_matches(path: Path, file_type: str) -> bool:
    if file_type == "pdf":
        with path.open("rb") as handle:
            return handle.read(5) == b"%PDF-"
    if file_type == "docx":
        with path.open("rb") as handle:
            if handle.read(2) != b"PK":
                return False
        try:
            with zipfile.ZipFile(path) as archive:
                return "word/document.xml" in archive.namelist()
        except zipfile.BadZipFile:
            return False
    # TXT is verified by decoding it during extraction.
    return True


def read_upload(upload, file_type: str) -> tuple[Path, int]:
    """Save the browser upload to a temporary file and validate its contents."""
    incoming = MATERIAL_DIR / "_incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    tmp = incoming / f"{uuid.uuid4().hex}.{file_type}"
    try:
        upload.save(str(tmp))
    except Exception as exc:  # disk full, permissions, interrupted upload
        tmp.unlink(missing_ok=True)
        raise ValidationError(
            "The upload could not be written to disk. Check the server's free space and retry."
        ) from exc

    try:
        size = tmp.stat().st_size
        if size == 0:
            raise ValidationError(
                "That file is empty. Choose the document you want to study and upload it again."
            )
        if size > MAX_MATERIAL_BYTES:
            raise MaterialTooLarge(
                f"That file is {size / (1024 * 1024):.1f} MB. Study materials are limited to "
                f"{MAX_MATERIAL_MB} MB — split the document or upload a smaller export."
            )
        if not content_matches(tmp, file_type):
            raise UnsupportedMaterial(
                "The file contents do not match its extension. Re-export the document and upload it again.",
                details={"fileType": file_type},
            )
    except Exception:
        tmp.unlink(missing_ok=True)
        raise

    return tmp, size


def store(tmp: Path, subject_id: str, file_type: str) -> str:
    """Move a validated upload into the subject folder under a generated name."""
    target_dir = MATERIAL_DIR / subject_key(subject_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}{EXTENSION_FOR[file_type]}"
    try:
        tmp.replace(target_dir / stored_name)
    except OSError as exc:
        raise ValidationError(
            "The uploaded file could not be stored. Retry the upload."
        ) from exc
    return stored_name


def stored_path(subject_id: str, stored_name: str) -> Path:
    """Resolve a stored document path, refusing anything outside the folder."""
    name = (stored_name or "").strip()
    if not SAFE_STORED.fullmatch(name):
        raise ValidationError("That stored document name is not valid.")
    base = MATERIAL_DIR.resolve()
    candidate = (MATERIAL_DIR / subject_key(subject_id) / name).resolve()
    try:
        candidate.relative_to(base)
    except ValueError as exc:
        raise ValidationError("That document path is outside the upload folder.") from exc
    return candidate


def remove_file(subject_id: str, stored_name: str) -> None:
    try:
        path = stored_path(subject_id, stored_name)
    except ValidationError:
        return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


@dataclass
class Extraction:
    text: str
    page_count: int | None = None
    warnings: list[str] = field(default_factory=list)


def _page_text(page) -> str:
    blocks = page.get_text("blocks")
    if not blocks:
        return ""
    ordered = sorted(blocks, key=lambda block: (round(block[1] / 4), block[0]))
    lines = [pdf_service.clean_text(str(block[4] or "")) for block in ordered]
    return "\n".join(line for line in lines if line).strip()


def _extract_pdf(path: Path) -> Extraction:
    import fitz

    try:
        document = fitz.open(str(path))
    except Exception as exc:
        raise MaterialExtractionFailed(
            "That PDF could not be opened. It may be corrupted or password protected."
        ) from exc

    warnings: list[str] = []
    try:
        if getattr(document, "needs_pass", False):
            raise MaterialExtractionFailed(
                "This PDF is password protected. Remove the password and upload it again."
            )
        pages: list[str] = []
        for index, page in enumerate(document):
            text = _page_text(page)
            if text:
                pages.append(text)
            else:
                warnings.append(
                    f"Page {index + 1} has no selectable text, so it was skipped."
                )
        return Extraction(
            text=pdf_service.clean_text("\n\n".join(pages)),
            page_count=document.page_count,
            warnings=warnings[:8],
        )
    finally:
        document.close()


def _extract_docx(path: Path) -> Extraction:
    try:
        import docx
    except ImportError as exc:
        raise MaterialExtractionFailed(
            "DOCX reading is not installed on this server. Run pip install -r requirements.txt "
            "in backend/ and upload the document again."
        ) from exc

    try:
        document = docx.Document(str(path))
    except Exception as exc:
        raise MaterialExtractionFailed(
            "That DOCX could not be opened. Re-save it from Word or Google Docs and upload it again."
        ) from exc

    lines: list[str] = []
    for paragraph in document.paragraphs:
        text = (paragraph.text or "").strip()
        if text:
            lines.append(text)
    for table in document.tables:
        for row in table.rows:
            cells = [(cell.text or "").strip() for cell in row.cells]
            line = " | ".join(cell for cell in cells if cell)
            if line:
                lines.append(line)
    return Extraction(text=pdf_service.clean_text("\n".join(lines)), page_count=None)


def _extract_txt(path: Path) -> Extraction:
    raw = path.read_bytes()
    warnings: list[str] = []
    text: str | None = None

    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        try:
            text = raw.decode("utf-16")
        except UnicodeDecodeError:
            text = None
    if text is None:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                text = raw.decode("cp1252")
            except UnicodeDecodeError:
                text = raw.decode("latin-1", errors="replace")
                if "\ufffd" in text:
                    warnings.append(
                        "Some characters could not be decoded and were replaced."
                    )
            warnings.append(
                "This text file is not UTF-8; it was decoded with a fallback encoding."
            )
    return Extraction(text=pdf_service.clean_text(text), page_count=None, warnings=warnings)


def extract(path: Path, file_type: str) -> Extraction:
    if not path.exists():
        raise MaterialExtractionFailed(
            "The uploaded document could not be found on the server. Upload it again."
        )
    try:
        if file_type == "pdf":
            extraction = _extract_pdf(path)
        elif file_type == "docx":
            extraction = _extract_docx(path)
        elif file_type == "txt":
            extraction = _extract_txt(path)
        else:
            raise UnsupportedMaterial("That document type cannot be read.")
    except ServiceError:
        raise
    except Exception as exc:
        raise MaterialExtractionFailed(
            "The text could not be read from this document. Re-export it or upload a different copy."
        ) from exc

    extraction.text = extraction.text.strip()
    if len(extraction.text) > MATERIAL_MAX_TEXT_CHARS:
        extraction.text = extraction.text[:MATERIAL_MAX_TEXT_CHARS]
        extraction.warnings.append(
            "This document is very long; only the first part was stored for study."
        )
    return extraction


def window(text: str, offset: int, limit: int) -> tuple[str, int, bool]:
    """Return a slice of extracted text, the next offset and whether more is left."""
    start = max(0, min(offset, len(text)))
    end = min(len(text), start + max(1, limit))
    return text[start:end], end, end < len(text)
