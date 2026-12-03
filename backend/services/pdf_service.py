"""PDF text extraction with PyMuPDF and an optional Tesseract OCR fallback."""

from __future__ import annotations

import io
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import fitz  # PyMuPDF

from config import OCR_DPI, OCR_ENABLED, OCR_LANG
from errors import (
    EmptyPdf,
    EncryptedPdf,
    InvalidPdf,
    OcrUnavailable,
    UnsupportedDocument,
)

# Below this many characters a page carries no usable text layer.
MIN_PAGE_CHARS = 20
MIN_DOCUMENT_CHARS = 60

LIGATURES = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
}

TESSERACT_CANDIDATES = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
)


@dataclass
class PageText:
    number: int
    text: str
    used_ocr: bool = False


@dataclass
class Extraction:
    text: str
    page_count: int
    needs_ocr: bool = False
    pages_without_text: list[int] = field(default_factory=list)
    ocr_used: bool = False
    warnings: list[str] = field(default_factory=list)


def clean_text(text: str) -> str:
    for source, replacement in LIGATURES.items():
        text = text.replace(source, replacement)
    text = text.replace("\u00ad", "").replace("\u200b", "").replace("\ufeff", "")
    text = text.replace("\u00a0", " ").replace("\u202f", " ")
    for bullet in ("\uf0b7", "\uf0a7", "\uf0d8", "\uf0fc", "\u25aa"):
        text = text.replace(bullet, "•")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Re-join words hyphenated across a line break.
    text = re.sub(r"(?<=\w)-\n(?=\w)", "", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _open(path: Path) -> "fitz.Document":
    if not path.exists():
        raise InvalidPdf("The uploaded file could not be found on the server. Please upload it again.")
    try:
        document = fitz.open(str(path))
    except Exception as exc:  # PyMuPDF raises a few file-specific error types
        raise InvalidPdf(
            "That file could not be opened as a PDF. It may be corrupted or saved in a different format."
        ) from exc
    if getattr(document, "needs_pass", False):
        document.close()
        raise EncryptedPdf("This PDF is password protected. Remove the password and upload it again.")
    if document.page_count == 0:
        document.close()
        raise EmptyPdf("This PDF has no pages. Upload the full syllabus document.")
    return document


def probe(path: Path) -> int:
    """Synchronous sanity check used before a subject row is created."""
    document = _open(path)
    try:
        return document.page_count
    finally:
        document.close()


def _page_text(page: "fitz.Page") -> str:
    blocks = page.get_text("blocks")
    if not blocks:
        return ""
    ordered = sorted(blocks, key=lambda block: (round(block[1] / 4), block[0]))
    lines: list[str] = []
    for block in ordered:
        chunk = clean_text(str(block[4] or ""))
        if chunk:
            lines.append(chunk)
    return "\n".join(lines)


def _tesseract_binary() -> str | None:
    found = shutil.which("tesseract")
    if found:
        return found
    for candidate in TESSERACT_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    return None


def ocr_available() -> tuple[bool, str]:
    if not OCR_ENABLED:
        return False, "OCR is switched off on the server (OCR_ENABLED=false)."
    try:
        import pytesseract  # noqa: F401
        from PIL import Image  # noqa: F401
    except ImportError:
        return False, "Install the optional OCR packages (pytesseract and Pillow) to read scanned PDFs."
    binary = _tesseract_binary()
    if not binary:
        return False, "Install the Tesseract binary to read scanned PDFs."
    return True, binary


def _ocr_page(page: "fitz.Page") -> str:
    import pytesseract
    from PIL import Image

    binary = _tesseract_binary()
    if not binary:
        raise OcrUnavailable("Tesseract is not installed, so scanned pages cannot be read yet.")
    pytesseract.pytesseract.tesseract_cmd = binary
    pixmap = page.get_pixmap(dpi=OCR_DPI, alpha=False)
    image = Image.open(io.BytesIO(pixmap.tobytes("png")))
    return clean_text(pytesseract.image_to_string(image, lang=OCR_LANG, config="--psm 6"))


def extract(path: Path) -> Extraction:
    document = _open(path)
    warnings: list[str] = []
    pages: list[PageText] = []
    try:
        for index, page in enumerate(document):
            number = index + 1
            text = _page_text(page)
            if len(text) < MIN_PAGE_CHARS:
                pages.append(PageText(number=number, text=""))
            else:
                pages.append(PageText(number=number, text=text))
        page_count = document.page_count

        without_text = [page.number for page in pages if not page.text]
        total_chars = sum(len(page.text) for page in pages)
        needs_ocr = total_chars < MIN_DOCUMENT_CHARS or len(without_text) == page_count

        ocr_used = False
        if needs_ocr and not all(page.text for page in pages):
            available, reason = ocr_available()
            if not available:
                raise OcrUnavailable(
                    "This PDF looks scanned or image-only. " + reason + " You can also upload a text-based syllabus."
                )
            for page in pages:
                if page.text:
                    continue
                fitz_page = document[page.number - 1]
                try:
                    page.text = _ocr_page(fitz_page)
                    page.used_ocr = bool(page.text)
                    ocr_used = ocr_used or page.used_ocr
                except Exception:
                    warnings.append(
                        f"Page {page.number} could not be read by OCR. Check that scan quality before relying on it."
                    )
            if not any(page.text for page in pages):
                raise UnsupportedDocument(
                    "No readable text was found even with OCR. Try a clearer scan or a text-based syllabus PDF."
                )
            warnings.append("OCR was used because the PDF has no text layer. Verify the extracted structure carefully.")
        else:
            for number in without_text:
                warnings.append(f"Page {number} has no selectable text; it was skipped or read as an image.")
            if without_text:
                warnings.append(
                    "Some pages are image-only. Install Tesseract and enable OCR to read scanned syllabus pages."
                )

        text_parts = [page.text for page in pages if page.text]
        text = clean_text("\n\n".join(text_parts))
        if len(text) < MIN_DOCUMENT_CHARS:
            raise UnsupportedDocument(
                "Almost no text could be read from this PDF. It may be a scan without OCR support."
            )
        return Extraction(
            text=text,
            page_count=page_count,
            needs_ocr=needs_ocr,
            pages_without_text=without_text,
            ocr_used=ocr_used,
            warnings=warnings,
        )
    finally:
        document.close()


def sha256_of(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 256), b""):
            digest.update(chunk)
    return digest.hexdigest()


def looks_like_pdf(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            return handle.read(5) == b"%PDF-"
    except OSError:
        return False
