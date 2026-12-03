"""Local previous-year question paper intelligence for Phase 4.2.

Everything here is deterministic and explainable: PyMuPDF reads the text page by
page, regular expressions pull numbered questions and their marks, TF-IDF cosine
similarity with token overlap groups repeated questions, and syllabus topics are
matched by name matching plus text similarity.

No AI provider is called. Nothing is invented: a mark that cannot be read stays
empty, a question that cannot be mapped stays Unmapped, and both are flagged for
manual review instead of being guessed.
"""

from __future__ import annotations

import hashlib
import math
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import fitz

from config import (
    MAX_PYQ_BYTES,
    MAX_PYQ_MB,
    PYQ_DIR,
    PYQ_MAPPING_THRESHOLD,
    PYQ_MAX_QUESTION_CHARS,
    PYQ_MAX_TEXT_CHARS,
    PYQ_MIN_QUESTION_CHARS,
    PYQ_SIMILARITY_THRESHOLD,
)
from errors import (
    MaterialExtractionFailed,
    MaterialTooLarge,
    ScannedPaper,
    UnsupportedMaterial,
    ValidationError,
)
from models import pyq as pyq_model
from models import syllabus as syllabus_model
from services import material_service, pdf_service

FILE_TYPE = "pdf"
EXTENSION = ".pdf"
# Browsers report several types for the same PDF; the bytes are verified too.
MIME_TYPES = {"application/pdf", "application/x-pdf", "application/octet-stream"}
SAFE_STORED = re.compile(r"[A-Za-z0-9._-]{1,80}")

# A bare page number or a running "Page 3 of 12" line carries no question text.
FURNITURE_RE = re.compile(r"(?:page\s*)?\d{1,3}(?:\s*(?:of|/)\s*\d{1,3})?", re.IGNORECASE)

SECTION_RE = re.compile(
    r"^[ \t]*(?:section|part)[ \t]*[-–—:]?[ \t]*([a-z]|\d{1,2})[ \t]*"
    r"(?:[-–—:.][ \t]*[a-z0-9 &,'()/-]{0,70})?$",
    re.IGNORECASE,
)

# "3. ...", "3) ...", "Q3. ..." and "Question 3: ..." at the start of a line.
# A space after the punctuation keeps sub-numbering such as "1.2" out.
NUMBER_RE = re.compile(
    r"^[ \t]{0,6}(?:q(?:uestion|n)?[ \t]*[.:]?[ \t]*)?(\d{1,3})[ \t]*[.):][ \t]+(.+)$",
    re.IGNORECASE,
)

MARKS_PATTERNS = (
    re.compile(r"\(\s*(\d{1,3})\s*marks?\s*\)", re.IGNORECASE),
    re.compile(r"\[\s*(\d{1,3})\s*marks?\s*\]", re.IGNORECASE),
    re.compile(r"[-–—]\s*(\d{1,3})\s*marks?\b", re.IGNORECASE),
    re.compile(r"\b(\d{1,3})\s*marks?\b", re.IGNORECASE),
    re.compile(r"\(\s*(\d{1,3})\s*m\s*\)", re.IGNORECASE),
)

# Table-oriented papers print the question number, the question text, the marks
# and the CO/Bloom's columns in separate cells. Reading those pages as plain
# lines mixes the columns, so the cells are read with their coordinates.
QID_NUMBER_RE = re.compile(r"^(\d{1,3})$")
PART_RE = re.compile(r"\bPART\s*[-–—:]?\s*([A-Z])\b", re.IGNORECASE)
PART_COUNT_RE = re.compile(
    r"\(\s*(\d{1,3})\s*[*x×]\s*(\d{1,3})\s*=\s*(\d{1,4})\s*marks?\s*\)",
    re.IGNORECASE,
)
MARKS_CELL_RE = re.compile(r"^marks?$", re.IGNORECASE)
ROMAN_RE = re.compile(r"^(?:i{1,3}|iv|v|vi{0,3}|ix|x)$", re.IGNORECASE)
DECIMAL_RE = re.compile(r"^\d+\.\d+$")

# Table headers and the Bloom's grid carry these words, never a question.
TABLE_WORDS = frozenset(
    """
    question questions marks co no q.no. qno revised bloom's cognitive level
    percentage code remembering understanding applying analyzing evaluating
    creating r u ap an e c co1 co2 co3 co4 coo3 ccoo
    """.split()
)

SENTENCE_END = (".", "?", "!", ":", ";")

TOKEN_RE = re.compile(r"[a-z][a-z0-9+#]{1,}")

STOPWORDS = frozenset(
    """
    a about above after again against all also am an and any are as at be been
    before being below between both but by can could did do does doing down
    during each either explain discuss describe define give state list show
    write why how what when where which while who whom will with within would
    you your has have having here how if in into is it its just may me more most
    must no nor not now of off on once only or other our out over own same she
    should so some such than that the their them then there these they this
    those through to too under until up very was we were what when where which
    while who why will with would
    """.split()
)

# Two questions must share this much vocabulary before similarity is trusted,
# so unrelated questions that merely share a technical word stay apart.
MIN_TOKEN_OVERLAP = 0.4
MIN_TOKENS_FOR_SIMILARITY = 4


# --------------------------------------------------------------------------- #
# Upload validation and storage
# --------------------------------------------------------------------------- #

def classify(filename: str, mimetype: str) -> None:
    """Accept only PDF exam papers, checked by name and reported type."""
    suffix = Path(material_service.safe_name(filename)).suffix.lower()
    if suffix != EXTENSION:
        raise UnsupportedMaterial(
            "Previous year question papers are added as PDF. Export this paper as a "
            "PDF and upload it again.",
            details={"allowed": [FILE_TYPE]},
        )
    mime = (mimetype or "").split(";")[0].strip().lower()
    if mime and mime not in MIME_TYPES:
        raise UnsupportedMaterial(
            f"This file is named {suffix} but the browser reported {mime}. Export the "
            "paper as a PDF and upload the result.",
            details={"fileType": FILE_TYPE, "mimeType": mime},
        )


def read_upload(upload) -> tuple[Path, int]:
    """Save the browser upload to a temporary file and check its contents."""
    incoming = PYQ_DIR / "_incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    tmp = incoming / f"{uuid.uuid4().hex}.pdf"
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
                "That file is empty. Choose the question paper you want to analyse and upload it again."
            )
        if size > MAX_PYQ_BYTES:
            raise MaterialTooLarge(
                f"That file is {size / (1024 * 1024):.1f} MB. Question papers are limited "
                f"to {MAX_PYQ_MB} MB — upload the paper on its own or a smaller export."
            )
        if not pdf_service.looks_like_pdf(tmp):
            raise UnsupportedMaterial(
                "The file contents do not match its .pdf extension. Re-export the paper and upload it again.",
                details={"fileType": FILE_TYPE},
            )
    except Exception:
        tmp.unlink(missing_ok=True)
        raise

    return tmp, size


def store(tmp: Path, subject_id: str) -> str:
    """Move a validated upload into the subject folder under a generated name."""
    target_dir = PYQ_DIR / material_service.subject_key(subject_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}.pdf"
    try:
        tmp.replace(target_dir / stored_name)
    except OSError as exc:
        raise ValidationError("The uploaded paper could not be stored. Retry the upload.") from exc
    return stored_name


def stored_path(subject_id: str, stored_name: str) -> Path:
    """Resolve a stored paper, refusing anything outside the upload folder."""
    name = (stored_name or "").strip()
    if not SAFE_STORED.fullmatch(name):
        raise ValidationError("That stored paper name is not valid.")
    base = PYQ_DIR.resolve()
    candidate = (PYQ_DIR / material_service.subject_key(subject_id) / name).resolve()
    try:
        candidate.relative_to(base)
    except ValueError as exc:
        raise ValidationError("That paper path is outside the upload folder.") from exc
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


def sha256_of(path: Path) -> str:
    return pdf_service.sha256_of(path)


def display_name(raw: str) -> str:
    return material_service.display_name(raw)


# --------------------------------------------------------------------------- #
# Page-by-page text extraction
# --------------------------------------------------------------------------- #

@dataclass
class PageWord:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2


@dataclass
class GridColumn:
    x0: float
    x1: float


@dataclass
class GridRow:
    y0: float
    y1: float


@dataclass
class PageGrid:
    """The ruled table of one page: its rows and the columns that matter."""

    rows: list[GridRow]
    number: GridColumn
    text: GridColumn
    marks: GridColumn | None


@dataclass
class PageText:
    number: int
    text: str
    words: list[PageWord] = field(default_factory=list)
    grid: PageGrid | None = None


@dataclass
class PaperText:
    text: str
    pages: list[PageText]
    page_count: int
    warnings: list[str] = field(default_factory=list)


def _clean_line(raw: str) -> str:
    return re.sub(r"\s+", " ", pdf_service.clean_text(raw)).strip()


def _page_words(page: "fitz.Page") -> list[PageWord]:
    words: list[PageWord] = []
    for raw in page.get_text("words"):
        cleaned = _clean_line(str(raw[4]) if len(raw) > 4 else "")
        if not cleaned:
            continue
        words.append(
            PageWord(float(raw[0]), float(raw[1]), float(raw[2]), float(raw[3]), cleaned)
        )
    return words


def _cell_text(page: "fitz.Page", cell) -> str:
    try:
        return page.get_textbox(fitz.Rect(cell)) or ""
    except Exception:
        return ""


def _in_row(word: PageWord, row: GridRow) -> bool:
    return row.y0 - 1.5 <= word.cy < row.y1 + 1.5


def _in_column(word: PageWord, column: GridColumn) -> bool:
    return column.x0 - 1.5 <= word.cx <= column.x1 + 1.5


def _line_texts(words: list[PageWord]) -> list[str]:
    """Join words into their visual lines, keeping the printed order."""
    ordered = sorted(words, key=lambda word: (word.cy, word.x0))
    lines: list[list[PageWord]] = []
    anchor: float | None = None
    for word in ordered:
        if anchor is None or abs(word.cy - anchor) > 4.0:
            lines.append([])
            anchor = word.cy
        lines[-1].append(word)
    cleaned = []
    for line in lines:
        text = " ".join(word.text for word in sorted(line, key=lambda item: item.x0))
        text = re.sub(r"\s{2,}", " ", text).strip()
        if text:
            cleaned.append(text)
    return cleaned


def _is_table_noise(lines: list[str]) -> bool:
    """True for table headers, CO/Bloom's columns and percentage rows."""
    if not lines:
        return True
    words = re.findall(r"[A-Za-z']+", " ".join(lines))
    if not words:
        return True
    meaningful = [
        word
        for word in words
        if word.lower().strip("'") not in TABLE_WORDS
        and not ROMAN_RE.fullmatch(word)
    ]
    return not meaningful


def _identifier(words: list[PageWord]) -> str:
    """Build "11(a)" or "12(b)(ii)" from one or more number-cell fragments."""
    number = ""
    letter = ""
    roman = ""
    for word in sorted(words, key=lambda item: (item.cy, item.x0)):
        token = word.text.strip().strip(".")
        if not token:
            continue
        match = QID_NUMBER_RE.fullmatch(token)
        if match and not number:
            number = match.group(1)
            continue
        parts = re.findall(r"\(([a-z]+)\)", token)
        for part in parts:
            if not letter and not ROMAN_RE.fullmatch(part):
                letter = part
            elif not roman and ROMAN_RE.fullmatch(part):
                roman = part
        if parts:
            continue
        cleaned = token.strip("()").lower()
        if not cleaned:
            continue
        if not letter and len(cleaned) == 1 and cleaned.isalpha() and not ROMAN_RE.fullmatch(cleaned):
            letter = cleaned
            continue
        if not roman and ROMAN_RE.fullmatch(cleaned):
            roman = cleaned
    if not number:
        return ""
    identifier = number
    if letter:
        identifier += f"({letter})"
    if roman:
        identifier += f"({roman})"
    return identifier


def _marks_value(words: list[PageWord]) -> int | None:
    values: list[int] = []
    for word in words:
        token = word.text.strip().strip("|")
        if not re.fullmatch(r"\d{1,3}", token):
            continue
        value = int(token)
        if 1 <= value <= 100:
            values.append(value)
    return values[0] if len(values) == 1 else None


def _page_grid(page: "fitz.Page", words: list[PageWord]) -> PageGrid | None:
    """Read the ruled table's rows and the number, wording and marks columns."""
    try:
        found = page.find_tables()
    except Exception:
        return None
    tables = list(getattr(found, "tables", []) or [])
    if not tables:
        return None
    table = max(tables, key=lambda item: len(getattr(item, "rows", []) or []))
    rows: list[tuple[float, float, list]] = []
    for row in getattr(table, "rows", []) or []:
        cells = [cell for cell in (getattr(row, "cells", None) or []) if cell]
        if len(cells) < 3:
            continue
        rows.append((float(row.bbox[1]), float(row.bbox[3]), cells))
    if len(rows) < 2:
        return None

    def longest(cells: list) -> int:
        return max(len(_cell_text(page, cell).strip()) for cell in cells)

    reference = max(rows, key=lambda item: longest(item[2]))
    columns = sorted(
        (GridColumn(float(cell[0]), float(cell[2])) for cell in reference[2]),
        key=lambda column: column.x0,
    )
    columns = [column for column in columns if column.x1 - column.x0 > 4]
    if len(columns) < 2:
        return None

    bands = [GridRow(start, end) for start, end, _ in rows]
    number = columns[0]
    counts: dict[int, int] = {id(column): 0 for column in columns[1:]}
    for word in words:
        for column in columns[1:]:
            if _in_column(word, column):
                counts[id(column)] += len(word.text)
    text_column = max(columns[1:], key=lambda column: counts.get(id(column), 0))
    if counts.get(id(text_column), 0) < 40:
        return None

    marks: GridColumn | None = None
    for _, _, cells in rows:
        for cell in cells:
            if not MARKS_CELL_RE.fullmatch(_clean_line(_cell_text(page, cell))):
                continue
            for column in columns:
                if abs(column.x0 - float(cell[0])) <= 4 and column is not number:
                    marks = column
                    break
            if marks is not None:
                break
        if marks is not None:
            break
    if marks is None:
        # No header: a marks column is the column of short whole numbers that
        # sits between the wording and the CO/Bloom's columns.
        for column in columns:
            if column is number or column is text_column:
                continue
            integers = [
                word
                for word in words
                if _in_column(word, column)
                and re.fullmatch(r"\d{1,3}", word.text)
                and 1 <= int(word.text) <= 100
            ]
            if len(integers) >= 2:
                marks = column
                break

    return PageGrid(rows=bands, number=number, text=text_column, marks=marks)


def _page_text(page: "fitz.Page") -> str:
    blocks = page.get_text("blocks")
    if not blocks:
        return ""
    ordered = sorted(blocks, key=lambda block: (round(block[1] / 4), block[0]))
    lines: list[str] = []
    for block in ordered:
        for raw in str(block[4] or "").replace("\r", "\n").split("\n"):
            cleaned = _clean_line(raw)
            if cleaned:
                lines.append(cleaned)
    return "\n".join(lines)


def extract(path: Path) -> PaperText:
    """Read every page, keeping its number so questions can cite their source."""
    if not path.exists():
        raise MaterialExtractionFailed(
            "The uploaded paper could not be found on the server. Upload it again."
        )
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
                "This paper is password protected. Remove the password and upload it again."
            )
        page_count = document.page_count
        if page_count == 0:
            raise MaterialExtractionFailed("This PDF has no pages. Upload the full paper.")
        pages: list[PageText] = []
        for index, page in enumerate(document):
            text = _page_text(page)
            words = _page_words(page)
            grid = _page_grid(page, words) if text.strip() else None
            pages.append(
                PageText(number=index + 1, text=text, words=words, grid=grid)
            )
            if not text.strip() and len(warnings) < 8:
                warnings.append(f"Page {index + 1} has no selectable text, so it was skipped.")
    finally:
        document.close()

    readable = [page for page in pages if page.text.strip()]
    if not readable:
        raise ScannedPaper(
            "This PDF looks scanned or image only. PYQ analysis needs a PDF with "
            "selectable text, because OCR is not part of this module. Upload an "
            "electronic copy of the paper or a text-based export."
        )
    if len(readable) < page_count:
        warnings.append(
            f"{page_count - len(readable)} page(s) had no selectable text, so their questions "
            "were not read."
        )

    text = pdf_service.clean_text("\n\n".join(page.text for page in readable))
    if len(text) > PYQ_MAX_TEXT_CHARS:
        text = text[:PYQ_MAX_TEXT_CHARS]
        warnings.append("This paper is very long; only the first part was analysed.")
    return PaperText(text=text, pages=pages, page_count=page_count, warnings=warnings)


# --------------------------------------------------------------------------- #
# Question and mark extraction
# --------------------------------------------------------------------------- #

@dataclass
class ExtractedQuestion:
    number: str
    text: str
    marks: int | None
    section: str
    page: int
    position: int
    review_reason: str = ""


def _strip_furniture(lines: list[str]) -> list[str]:
    trimmed = list(lines)
    while trimmed and FURNITURE_RE.fullmatch(trimmed[0].strip()):
        trimmed.pop(0)
    while trimmed and FURNITURE_RE.fullmatch(trimmed[-1].strip()):
        trimmed.pop()
    return trimmed


def _split_marks(text: str) -> tuple[str, int | None]:
    """Return the question wording without its trailing mark phrase."""
    value = re.sub(r"\s+", " ", text).strip()
    for pattern in MARKS_PATTERNS:
        matches = list(pattern.finditer(value))
        if not matches:
            continue
        last = matches[-1]
        try:
            marks = int(last.group(1))
        except (TypeError, ValueError):
            continue
        if not 1 <= marks <= 100:
            continue
        head = f"{value[: last.start()]} {value[last.end():]}".strip()
        head = re.sub(r"[\s\-–—:,;]+$", "", head)
        head = re.sub(r"^[\s\-–—:,;]+", "", head)
        head = re.sub(r"\s+([.,;:!?)])", r"\1", head)
        head = re.sub(r"\s{2,}", " ", head)
        return (head or value), marks
    return value, None


def _flush(current: dict[str, Any] | None, out: list[ExtractedQuestion]) -> None:
    if not current:
        return
    joined = re.sub(r"\s+", " ", " ".join(current["lines"])).strip()
    text, marks = _split_marks(joined)
    text = text.strip()
    if len(text) < 3:
        return
    reason = ""
    if marks is None:
        reason = "marks_missing"
    elif len(text) < PYQ_MIN_QUESTION_CHARS:
        reason = "text_incomplete"
    out.append(
        ExtractedQuestion(
            number=str(current["number"]),
            text=text[:PYQ_MAX_QUESTION_CHARS],
            marks=marks,
            section=str(current["section"]),
            page=int(current["page"]),
            position=len(out),
            review_reason=reason,
        )
    )


def _is_grid_page(page: PageText) -> bool:
    return page.grid is not None


def _grid_questions(
    page: PageText,
    section: str,
    part: dict[str, Any] | None,
    questions: list[ExtractedQuestion],
    parts: list[dict[str, Any]],
) -> tuple[str, dict[str, Any] | None]:
    """Read one table page: each row is a question, each column one field."""
    grid = page.grid
    if grid is None:
        return section, part
    for row in grid.rows:
        row_words = [word for word in page.words if _in_row(word, row)]
        if not row_words:
            continue
        joined = " ".join(
            word.text for word in sorted(row_words, key=lambda item: (item.cy, item.x0))
        )

        heading = PART_RE.search(joined)
        if heading:
            formula = PART_COUNT_RE.search(joined)
            label = f"Part {heading.group(1).upper()}"
            part = {
                "label": label,
                "count": int(formula.group(1)) if formula else None,
                "marks": int(formula.group(2)) if formula else None,
                "questions": [],
            }
            parts.append(part)
            section = label
            continue

        lines = _line_texts([word for word in row_words if _in_column(word, grid.text)])
        if _is_table_noise(lines):
            continue
        if len(lines) == 1 and lines[0].lower() == "or":
            continue
        if lines[0].lower() == "or":
            lines = lines[1:]
            if not lines:
                continue

        number = _identifier([word for word in row_words if _in_column(word, grid.number)])

        # A row without a number is the rest of an unfinished question above
        # it, never a question of its own.
        if not number and questions:
            previous = questions[-1]
            if previous.text and not previous.text.endswith(SENTENCE_END):
                previous.text = f"{previous.text} {' '.join(lines)}".strip()
                continue

        # A numbered cell often starts with the last line of the question above it.
        if number and questions and len(lines) > 1 and lines[0].endswith(SENTENCE_END):
            previous = questions[-1]
            if previous.text and not previous.text.endswith(SENTENCE_END):
                previous.text = f"{previous.text} {lines[0]}".strip()
                lines = lines[1:]

        marks = None
        if grid.marks is not None:
            marks = _marks_value([word for word in row_words if _in_column(word, grid.marks)])
        if marks is None and part is not None:
            marks = part.get("marks")
        text = re.sub(r"\s+", " ", " ".join(lines)).strip()
        if len(text) < 3:
            continue
        question = ExtractedQuestion(
            number=number,
            text=text[:PYQ_MAX_QUESTION_CHARS],
            marks=marks,
            section=section,
            page=page.number,
            position=len(questions),
        )
        questions.append(question)
        if part is not None:
            part["questions"].append(question)

    return section, part


def _base_number(number: str) -> int | None:
    match = re.match(r"^(\d{1,3})", number or "")
    return int(match.group(1)) if match else None


def _infer_numbers(parts: list[dict[str, Any]]) -> None:
    """Fill a numbering gap only when the sequence leaves no doubt."""
    for part in parts:
        count = part.get("count")
        members = part.get("questions") or []
        if not count or len(members) != count:
            continue
        bases = [_base_number(question.number) for question in members]
        known = [base for base in bases if base is not None]
        if len(known) != len(set(known)):
            continue
        if any(base < 1 or base > count for base in known):
            continue
        missing = [number for number in range(1, count + 1) if number not in known]
        blanks = [question for question, base in zip(members, bases) if base is None]
        if not missing or len(missing) != len(blanks):
            continue
        for question, number in zip(blanks, missing):
            question.number = str(number)


def _mark_review(questions: list[ExtractedQuestion]) -> None:
    for question in questions:
        if question.review_reason:
            continue
        if not question.number:
            question.review_reason = "number_missing"
        elif question.marks is None:
            question.review_reason = "marks_missing"
        elif len(question.text) < PYQ_MIN_QUESTION_CHARS:
            question.review_reason = "text_incomplete"


def extract_questions(paper: PaperText) -> list[ExtractedQuestion]:
    """Pull numbered questions, their marks, section and source page."""
    questions: list[ExtractedQuestion] = []
    parts: list[dict[str, Any]] = []
    part: dict[str, Any] | None = None
    section = ""
    current: dict[str, Any] | None = None

    for page in paper.pages:
        if _is_grid_page(page):
            section, part = _grid_questions(page, section, part, questions, parts)
            continue

        lines = [line for line in (_clean_line(raw) for raw in page.text.splitlines()) if line]
        # A question that already carries its marks is complete. Anything printed
        # above the first question of the next page is a running header (exam
        # session, year), not more of that question's wording.
        if current is not None and _split_marks(" ".join(current["lines"]))[1] is not None:
            _flush(current, questions)
            current = None
        for line in _strip_furniture(lines):
            header = SECTION_RE.match(line)
            if header and not NUMBER_RE.match(line):
                _flush(current, questions)
                current = None
                section = f"Section {header.group(1).upper()}"
                continue

            numbered = NUMBER_RE.match(line)
            if numbered:
                _flush(current, questions)
                current = {
                    "number": numbered.group(1),
                    "page": page.number,
                    "section": section,
                    "lines": [numbered.group(2)],
                }
                continue

            if current is None:
                continue
            if len(" ".join(current["lines"])) < PYQ_MAX_QUESTION_CHARS:
                current["lines"].append(line)

    _flush(current, questions)
    _infer_numbers(parts)
    _mark_review(questions)
    return questions


def diagnostics(paper: PaperText) -> str:
    """Say what was read from each page when no question was recognised."""
    details = []
    for page in paper.pages:
        characters = len(re.sub(r"\s+", " ", page.text).strip())
        numbered = 0
        for line in page.text.splitlines():
            cleaned = _clean_line(line)
            if cleaned and NUMBER_RE.match(cleaned):
                numbered += 1
        layout = "table grid" if page.grid is not None else "text lines"
        details.append(
            f"page {page.number}: {characters} characters, "
            f"{numbered} numbered line(s), {layout}"
        )
    return (
        "Text was read from the PDF, but no question numbers were recognised. "
        + "; ".join(details)
        + "."
    )


# --------------------------------------------------------------------------- #
# Explainable text similarity
# --------------------------------------------------------------------------- #

def normalize_text(text: str) -> str:
    lowered = (text or "").lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9+# ]+", " ", lowered)).strip()


def tokens(text: str) -> list[str]:
    return [token for token in TOKEN_RE.findall(normalize_text(text)) if token not in STOPWORDS]


def _idf(documents: list[list[str]]) -> dict[str, float]:
    count = len(documents)
    if not count:
        return {}
    frequency: dict[str, int] = {}
    for document in documents:
        for token in set(document):
            frequency[token] = frequency.get(token, 0) + 1
    return {token: math.log((1 + count) / (1 + seen)) + 1 for token, seen in frequency.items()}


def _vector(document: list[str], idf: dict[str, float]) -> dict[str, float]:
    if not document:
        return {}
    counts: dict[str, int] = {}
    for token in document:
        if token in idf:
            counts[token] = counts.get(token, 0) + 1
    total = max(1, len(document))
    vector = {token: (count / total) * idf[token] for token, count in counts.items()}
    norm = math.sqrt(sum(value * value for value in vector.values()))
    if norm:
        vector = {token: value / norm for token, value in vector.items()}
    return vector


def cosine(left: dict[str, float], right: dict[str, float]) -> float:
    if len(left) > len(right):
        left, right = right, left
    return sum(value * right.get(token, 0.0) for token, value in left.items())


@dataclass
class Mapping:
    unit_id: str | None
    unit_number: int | None
    unit_title: str
    topic_id: str | None
    topic_name: str
    confidence: float


def topic_corpus(units: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Existing syllabus topics only: no topic is ever created here."""
    documents: list[dict[str, Any]] = []
    for unit in units:
        for topic in unit.get("topics") or []:
            subtopics = [
                str(subtopic.get("name") or "").strip()
                for subtopic in topic.get("subtopics") or []
                if str(subtopic.get("name") or "").strip()
            ]
            text = " ".join(
                part
                for part in [str(unit.get("unitTitle") or ""), str(topic.get("name") or ""), *subtopics]
                if part
            )
            documents.append(
                {
                    "unitId": unit.get("id"),
                    "unitNumber": unit.get("unitNumber"),
                    "unitTitle": str(unit.get("unitTitle") or ""),
                    "topicId": topic.get("id"),
                    "topicName": str(topic.get("name") or ""),
                    "subtopics": subtopics,
                    "text": text,
                }
            )
    return documents


def _phrase_seen(phrase: str, haystack: str) -> bool:
    cleaned = normalize_text(phrase)
    return len(cleaned) >= 4 and f" {cleaned} " in f" {haystack} "


def map_topic(
    text: str,
    documents: list[dict[str, Any]],
    vectors: list[dict[str, float]],
    idf: dict[str, float],
    document_tokens: list[set[str]],
) -> Mapping:
    """Map only with real evidence: a named topic, or shared wording above the bar."""
    empty = Mapping(None, None, "", None, "", 0.0)
    if not documents:
        return empty
    question_tokens = tokens(text)
    if not question_tokens:
        return empty
    question_set = set(question_tokens)
    question_vector = _vector(question_tokens, idf)
    lowered = normalize_text(text)
    best: dict[str, Any] | None = None
    best_score = 0.0
    for document, vector, terms in zip(documents, vectors, document_tokens):
        score = cosine(question_vector, vector)
        bonus = 0.0
        if _phrase_seen(document["topicName"], lowered):
            bonus = 0.35
        elif any(_phrase_seen(subtopic, lowered) for subtopic in document["subtopics"]):
            bonus = 0.3
        # Similarity alone is not evidence: two shared terms are the minimum, so a
        # single common word ("system", "management") can never attach a topic.
        shared = len(question_set & terms)
        if bonus == 0.0 and not (score >= PYQ_MAPPING_THRESHOLD and shared >= 2):
            continue
        combined = min(1.0, score + bonus)
        if combined > best_score + 1e-9:
            best_score = combined
            best = document
    if best is None or best_score < PYQ_MAPPING_THRESHOLD:
        return Mapping(None, None, "", None, "", round(best_score, 3))
    return Mapping(
        unit_id=best["unitId"],
        unit_number=best["unitNumber"],
        unit_title=best["unitTitle"],
        topic_id=best["topicId"],
        topic_name=best["topicName"],
        confidence=round(best_score, 3),
    )


def map_questions(subject_id: str, questions: list[ExtractedQuestion]) -> list[Mapping]:
    documents = topic_corpus(syllabus_model.load_units(subject_id))
    document_tokens = [tokens(document["text"]) for document in documents]
    idf = _idf(document_tokens)
    vectors = [_vector(tokens_, idf) for tokens_ in document_tokens]
    term_sets = [set(tokens_) for tokens_ in document_tokens]
    return [
        map_topic(question.text, documents, vectors, idf, term_sets)
        for question in questions
    ]


def question_rows(
    questions: list[ExtractedQuestion],
    mappings: list[Mapping],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for position, (question, mapping) in enumerate(zip(questions, mappings)):
        reason = question.review_reason
        if not reason and mapping.topic_id is None:
            reason = "unmapped"
        rows.append(
            {
                "number": question.number,
                "text": question.text,
                "marks": question.marks,
                "section": question.section,
                "page": question.page,
                "position": position,
                "unit_id": mapping.unit_id,
                "unit_number": mapping.unit_number,
                "unit_title": mapping.unit_title,
                "topic_id": mapping.topic_id,
                "topic_name": mapping.topic_name,
                "mapping_confidence": mapping.confidence,
                "needs_review": 1 if reason else 0,
                "review_reason": reason,
            }
        )
    return rows


# --------------------------------------------------------------------------- #
# Repeated question groups
# --------------------------------------------------------------------------- #

def _common(values: Iterable[Any]) -> Any:
    counts: dict[Any, int] = {}
    for value in values:
        if value in (None, ""):
            continue
        counts[value] = counts.get(value, 0) + 1
    if not counts:
        return None
    return max(counts.items(), key=lambda item: (item[1], str(item[0])))[0]


def build_groups(questions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group exact repeats and near duplicates, keeping every score explainable."""
    if len(questions) < 2:
        return []

    texts = [str(row.get("text") or "") for row in questions]
    normalized = [normalize_text(text) for text in texts]
    documents = [tokens(text) for text in texts]
    sets = [set(document) for document in documents]
    idf = _idf(documents)
    vectors = [_vector(document, idf) for document in documents]

    parent = list(range(len(questions)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left: int, right: int) -> None:
        root_left, root_right = find(left), find(right)
        if root_left != root_right:
            parent[root_right] = root_left

    exact: dict[str, list[int]] = {}
    for index, value in enumerate(normalized):
        exact.setdefault(value, []).append(index)
    for members in exact.values():
        for member in members[1:]:
            union(members[0], member)

    for left in range(len(questions)):
        if len(sets[left]) < MIN_TOKENS_FOR_SIMILARITY:
            continue
        for right in range(left + 1, len(questions)):
            if len(sets[right]) < MIN_TOKENS_FOR_SIMILARITY:
                continue
            if normalized[left] == normalized[right]:
                continue
            union_size = len(sets[left] | sets[right])
            if not union_size:
                continue
            if len(sets[left] & sets[right]) / union_size < MIN_TOKEN_OVERLAP:
                continue
            if cosine(vectors[left], vectors[right]) < PYQ_SIMILARITY_THRESHOLD:
                continue
            union(left, right)

    components: dict[int, list[int]] = {}
    for index in range(len(questions)):
        components.setdefault(find(index), []).append(index)

    groups: list[dict[str, Any]] = []
    for members in components.values():
        if len(members) < 2:
            continue
        is_exact = len({normalized[index] for index in members}) == 1
        pairs: list[float] = []
        for first in range(len(members)):
            for second in range(first + 1, len(members)):
                pairs.append(cosine(vectors[members[first]], vectors[members[second]]))
        representative = max(members, key=lambda index: (len(sets[index]), -index))
        confidence = 1.0 if is_exact else round(min(pairs), 3)
        similarities = []
        for index in members:
            if is_exact:
                similarities.append(1.0)
                continue
            others = [cosine(vectors[index], vectors[other]) for other in members if other != index]
            similarities.append(round(max(others), 3) if others else 1.0)
        groups.append(
            {
                "signature": hashlib.sha1(normalized[representative].encode("utf-8")).hexdigest()[:32],
                "kind": "exact" if is_exact else "similar",
                "label": texts[representative][:600],
                "confidence": confidence,
                "method": (
                    "exact normalised text match"
                    if is_exact
                    else "tf-idf cosine with token overlap"
                ),
                "marks": _common(questions[index].get("marks") for index in members),
                "unit_title": _common(str(questions[index].get("unit_title") or "") for index in members)
                or "",
                "topic_name": _common(str(questions[index].get("topic_name") or "") for index in members)
                or "",
                "question_ids": [questions[index]["id"] for index in members],
                "similarities": similarities,
            }
        )

    groups.sort(key=lambda group: (-len(group["question_ids"]), -group["confidence"]))
    return groups


def rebuild_groups(subject_id: str) -> int:
    """Recompute the stored repeat groups for a subject after a change."""
    questions = pyq_model.list_questions(subject_id=subject_id, limit=pyq_model.MAX_QUESTIONS)
    groups = build_groups(questions)
    pyq_model.replace_groups(subject_id, groups)
    return len(groups)


# --------------------------------------------------------------------------- #
# Subject-level analysis
# --------------------------------------------------------------------------- #

def _unit_label(row: dict[str, Any]) -> str:
    number = row.get("unit_number")
    title = str(row.get("unit_title") or "").strip()
    if number and title:
        return f"Unit {number} · {title}"
    if number:
        return f"Unit {number}"
    if title:
        return title
    return "Unmapped"


def _unit_sort(label: str) -> tuple[int, int, str]:
    if label == "Unmapped":
        return (1, 999, label)
    match = re.match(r"Unit (\d+)", label)
    return (0, int(match.group(1)) if match else 998, label)


def _years(group: dict[str, Any]) -> list[int]:
    years = {int(item["examYear"]) for item in group["items"] if item.get("examYear")}
    return sorted(years)


def analysis(subject_id: str) -> dict[str, Any]:
    """Statistics calculated only from the papers and questions actually stored."""
    from models import subject as subject_model

    subject = subject_model.get_subject(subject_id)
    if not subject:
        raise ValidationError("That subject no longer exists. Refresh the page.")

    papers = pyq_model.list_papers(subject_id=subject_id)
    questions = pyq_model.list_questions(subject_id=subject_id, limit=pyq_model.MAX_QUESTIONS)
    groups = pyq_model.list_groups(subject_id)
    active_groups = [group for group in groups if group["reviewState"] != "dismissed"]
    ready_papers = [paper for paper in papers if paper["status"] == "ready"]

    mark_counts: dict[int | None, int] = {}
    unit_counts: dict[str, int] = {}
    topic_counts: dict[str, int] = {}
    year_counts: dict[int, int] = {}
    for question in questions:
        mark_counts[question["marks"]] = mark_counts.get(question["marks"], 0) + 1
        label = _unit_label(question)
        unit_counts[label] = unit_counts.get(label, 0) + 1
        topic = str(question["topic_name"] or "").strip() or "Unmapped"
        topic_counts[topic] = topic_counts.get(topic, 0) + 1
        year = int(question["exam_year"] or 0)
        year_counts[year] = year_counts.get(year, 0) + 1

    mark_buckets = [
        {
            "label": f"{value} {'mark' if value == 1 else 'marks'}",
            "count": mark_counts[value],
            "value": value,
        }
        for value in sorted(key for key in mark_counts if key is not None)
    ]
    if None in mark_counts:
        mark_buckets.append(
            {"label": "Marks not identified", "count": mark_counts[None], "value": None}
        )

    unit_buckets = [
        {"label": label, "count": count}
        for label, count in sorted(unit_counts.items(), key=lambda item: _unit_sort(item[0]))
    ]
    topic_buckets = [
        {"label": label, "count": count}
        for label, count in sorted(topic_counts.items(), key=lambda item: (-item[1], item[0]))[:12]
    ]
    year_buckets = [
        {"label": str(year), "count": year_counts[year], "value": year}
        for year in sorted(year_counts)
    ]

    exact_groups = [group for group in active_groups if group["kind"] == "exact"]
    similar_groups = [group for group in active_groups if group["kind"] == "similar"]
    repeated_questions = sum(group["appearances"] for group in active_groups if group["appearances"] > 1)
    unmapped = sum(1 for question in questions if not question["topic_id"])
    review = sum(1 for question in questions if question["needs_review"])
    years = sorted({int(paper["exam_year"]) for paper in papers})

    if not papers:
        notice = (
            "No question papers have been uploaded for this subject yet, so there is no "
            "examination history to analyse."
        )
    elif not questions:
        notice = (
            f"{len(papers)} paper(s) uploaded, but no numbered questions could be read, so "
            "no frequency is shown."
        )
    else:
        notice = (
            f"Calculated from {len(ready_papers)} paper(s) used and {len(questions)} extracted "
            "question(s). Repeat counts describe past papers only; they never predict or "
            "guarantee a question in a future examination."
        )
        if len(ready_papers) <= 1:
            notice += (
                " A single paper cannot show a repetition pattern — upload more years to compare."
            )

    return {
        "subjectId": subject["id"],
        "subjectName": subject["name"],
        "papersUsed": len(ready_papers),
        "paperCount": len(papers),
        "questionCount": len(questions),
        "repeatedGroupCount": len(active_groups),
        "exactGroupCount": len(exact_groups),
        "similarGroupCount": len(similar_groups),
        "repeatedQuestionCount": repeated_questions,
        "unmappedCount": unmapped,
        "reviewCount": review,
        "markBuckets": mark_buckets,
        "unitBuckets": unit_buckets,
        "topicBuckets": topic_buckets,
        "yearBuckets": year_buckets,
        "years": years,
        "repeats": [
            {
                "id": group["id"],
                "label": group["label"],
                "kind": group["kind"],
                "appearances": group["appearances"],
                "years": _years(group),
                "confidence": group["confidence"],
                "marks": group["marks"],
                "unitTitle": group["unitTitle"],
                "topicName": group["topicName"],
            }
            for group in sorted(
                active_groups, key=lambda group: (-group["appearances"], -group["confidence"])
            )[:10]
        ],
        "notice": notice,
        "isEmpty": not papers or not questions,
        "generatedAt": pyq_model.now_iso(),
    }
