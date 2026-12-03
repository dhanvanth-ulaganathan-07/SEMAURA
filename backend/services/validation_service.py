"""Validate and normalise syllabus structure before it reaches the database.

The rules here are deliberately conservative: nothing invented is presented as
extracted. Anything that cannot be matched back to the document text is kept (so
a unit is never silently dropped) but flagged for the student to verify.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from errors import NoUnitsFound, ValidationError

ROMAN_VALUES = {
    "I": 1,
    "V": 5,
    "X": 10,
    "L": 50,
    "C": 100,
    "D": 500,
    "M": 1000,
}

STOPWORDS = {
    "a",
    "an",
    "the",
    "of",
    "and",
    "or",
    "to",
    "in",
    "for",
    "with",
    "on",
    "by",
    "from",
    "using",
    "into",
    "its",
    "their",
    "this",
    "that",
}

MAX_UNITS = 40
MAX_TOPICS_PER_UNIT = 80
MAX_SUBTOPICS_PER_TOPIC = 20
MAX_WARNINGS = 12

SMALL_WORDS = {
    "a",
    "an",
    "the",
    "and",
    "or",
    "of",
    "to",
    "in",
    "for",
    "with",
    "on",
    "at",
    "by",
    "from",
    "as",
    "vs",
}

ACRONYMS = {
    "AI",
    "ML",
    "SQL",
    "DBMS",
    "OS",
    "CPU",
    "GPU",
    "API",
    "NLP",
    "ER",
    "ACID",
    "TCP",
    "IP",
    "HTTP",
    "HTTPS",
    "RAM",
    "ROM",
    "UML",
    "IOT",
    "IO",
    "B",
    "B+",
}

JUNK_EXACT = {
    "l t p c",
    "ltpc",
    "l",
    "t",
    "p",
    "c",
    "total",
    "total periods",
    "periods",
    "hours",
    "credits",
    "semester",
    "syllabus",
}

PAGE_PATTERN = re.compile(r"^(?:page|pg|p)\.?\s*\d{1,4}$", re.IGNORECASE)
HOURS_PATTERN = re.compile(r"^\d{1,3}\s*(?:periods?|hours?|hrs?|marks?)?$", re.IGNORECASE)
CODE_PATTERN = re.compile(r"^[A-Za-z]{2,5}\s?[- ]?\s?\d{3,4}$")
MARKER_PATTERN = re.compile(r"^\s*(?:[-–—•·*]|\d{1,2}[.)]|[a-zA-Z][.)])\s+")


def _text(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", value.replace("\n", " ")).strip()


def smart_title(value: str) -> str:
    """Title-case an ALL-CAPS heading while keeping acronyms and small words."""
    words = value.split(" ")
    titled = []
    for index, word in enumerate(words):
        parts = []
        for part in word.split("-"):
            if not part:
                parts.append(part)
                continue
            upper = part.upper()
            if upper in ACRONYMS:
                parts.append(upper)
            elif 0 < index < len(words) - 1 and part.lower() in SMALL_WORDS:
                parts.append(part.lower())
            else:
                parts.append(part[:1].upper() + part[1:].lower())
        titled.append("-".join(parts))
    return " ".join(titled)


def _tidy_title(value: str) -> str:
    value = _text(value)
    value = MARKER_PATTERN.sub("", value)
    value = value.strip(" .,;:–—•·-")
    if value.isupper():
        value = smart_title(value)
    return value


def _unit_number(value: Any) -> int | None:
    if isinstance(value, int):
        return value if 1 <= value <= 99 else None
    if isinstance(value, str):
        raw = value.strip().upper()
        if raw.isdigit():
            number = int(raw)
            return number if 1 <= number <= 99 else None
        if raw and all(char in ROMAN_VALUES for char in raw) and raw == raw.upper():
            total = 0
            previous = 0
            for char in reversed(raw):
                current = ROMAN_VALUES[char]
                if current < previous:
                    total -= current
                else:
                    total += current
                previous = current
            return total if 1 <= total <= 40 else None
    return None


def _clean_trailing_amount(title: str) -> str:
    match = re.search(r"\s+(\d{1,3})\s*(?:periods?|hours?|hrs?)?\s*$", title, re.IGNORECASE)
    if match and len(title[: match.start()].strip()) >= 4:
        title = title[: match.start()].strip()
    return title.strip(" .,;:–—•·-")


def _is_junk_topic(name: str, code: str) -> bool:
    value = _text(name)
    trimmed = value.strip(" .,;:-–—•·")
    if len(trimmed) < 3:
        return True
    lowered = trimmed.lower()
    if lowered in JUNK_EXACT:
        return True
    if not re.search(r"[A-Za-z]", trimmed):
        return True
    if PAGE_PATTERN.fullmatch(trimmed):
        return True
    if re.fullmatch(r"\d{1,4}", trimmed):
        return True
    if HOURS_PATTERN.fullmatch(trimmed):
        return True
    if CODE_PATTERN.fullmatch(trimmed):
        return True
    if code and lowered.replace(" ", "") == code.lower().replace(" ", ""):
        return True
    if re.match(r"^(?:unit|module|chapter)\s+(?:[ivxlcdm]+|\d+)\b", lowered):
        return True
    if re.fullmatch(r"[ltpc](?:\s*[ltpc]){0,3}", lowered):
        return True
    if re.match(r"^(?:total|periods?|hours?|marks?|credits?)\b", lowered):
        return True
    if re.fullmatch(r"(?:co|po|co\s*/\s*po)\s*\d{0,2}", lowered):
        return True
    return False


def _strip_topic_marker(name: str) -> str:
    value = MARKER_PATTERN.sub("", _text(name))
    return value.strip(" .,;:–—•·-")


def _searchable(text: str) -> str:
    lowered = text.lower()
    for symbol in ("\u2013", "\u2014", "\u2022", "\u00b7", "\u2026", "\u2019", "\u201c", "\u201d"):
        lowered = lowered.replace(symbol, " ")
    return re.sub(r"[^a-z0-9 ]+", " ", lowered)


def _grounded(phrase: str, searchable: str) -> bool:
    """True when the phrase's words actually appear in the document text."""
    cleaned = _searchable(phrase).strip()
    if not cleaned or re.match(r"^unit \d+$", cleaned):
        return True
    tokens = [token for token in cleaned.split() if len(token) >= 2 and token not in STOPWORDS]
    if not tokens:
        return True
    found = sum(1 for token in tokens if token in searchable)
    if len(tokens) <= 2:
        return found == len(tokens)
    return found / len(tokens) >= 0.7


def name_from_filename(filename: str) -> str:
    stem = Path(filename or "syllabus").stem
    stem = re.sub(r"(?i)\b(syllabus|final|updated|new|copy|semester|syll)\b", " ", stem)
    stem = re.sub(r"[_\-.]+", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip(" .")
    return stem.title() if stem else "Untitled subject"


def _resolve_name(parsed_name: str, fallback_name: str, filename: str, warnings: list[str]) -> str:
    candidate = _tidy_title(parsed_name)
    sane = (
        3 <= len(candidate) <= 160
        and re.search(r"[A-Za-z]", candidate) is not None
        and not PAGE_PATTERN.fullmatch(candidate)
        and not CODE_PATTERN.fullmatch(candidate)
        and not re.match(r"^(?:unit|module)\b", candidate, re.IGNORECASE)
        and not re.search(r"\b(?:code|title|credits?|regulation)\b", candidate, re.IGNORECASE)
    )
    if sane:
        return candidate
    fallback = _tidy_title(fallback_name)
    if fallback:
        return fallback[:160]
    warnings.append(
        "The subject title could not be read from the document, so the file name is used. "
        "Rename the subject from the upload screen if it is wrong."
    )
    return name_from_filename(filename)[:160]


def _subject_code(value: Any, warnings: list[str]) -> str:
    code = _text(value).upper().replace("_", " ")
    if not code:
        return ""
    if CODE_PATTERN.fullmatch(code) or re.fullmatch(r"[A-Z]{2,5}\s?\d{3,5}", code):
        return code
    warnings.append(f"The subject code “{code[:20]}” does not look like a course code, so it was not saved.")
    return ""


def _string_list(value: Any, *, label: str, warnings: list[str], limit: int = 12) -> list[str]:
    if not isinstance(value, list):
        return []
    items: list[str] = []
    for raw in value:
        text = _strip_topic_marker(raw) if isinstance(raw, str) else _text(raw.get("text") if isinstance(raw, dict) else "")
        if not text or len(text) < 3:
            continue
        if text.lower() in {item.lower() for item in items}:
            continue
        items.append(text[:300])
    if len(items) > limit:
        warnings.append(f"Only the first {limit} {label}s are shown; the document listed more.")
        items = items[:limit]
    return items


def _topic_name(raw: Any) -> str:
    if isinstance(raw, dict):
        return _text(raw.get("topic_name") or raw.get("name") or raw.get("title"))
    return _text(raw)


def _subtopic_name(raw: Any) -> str:
    if isinstance(raw, dict):
        return _text(raw.get("subtopic_name") or raw.get("name") or raw.get("title"))
    return _text(raw)


def _add_warning(warnings: list[str], message: str) -> None:
    if message not in warnings:
        warnings.append(message)


def _trim_warnings(warnings: list[str]) -> list[str]:
    if len(warnings) <= MAX_WARNINGS:
        return warnings
    extra = len(warnings) - (MAX_WARNINGS - 1)
    return warnings[: MAX_WARNINGS - 1] + [f"…and {extra} more notes about this document."]


def validate_parsed(
    parsed: Any,
    source_text: str,
    *,
    fallback_name: str = "",
    filename: str = "syllabus.pdf",
) -> dict[str, Any]:
    if not isinstance(parsed, dict):
        raise NoUnitsFound(
            "The analysis did not return a usable syllabus structure. Retry the upload, or upload a clearer PDF."
        )

    warnings: list[str] = []
    requires_verification = False
    searchable = _searchable(source_text)

    name = _resolve_name(_text(parsed.get("subject")), fallback_name, filename, warnings)
    code = _subject_code(parsed.get("subject_code"), warnings)
    objectives = _string_list(parsed.get("objectives"), label="objective", warnings=warnings)
    outcomes = _string_list(parsed.get("outcomes"), label="outcome", warnings=warnings)
    reference_books = _string_list(
        parsed.get("reference_books") or parsed.get("referenceBooks"),
        label="reference book",
        warnings=warnings,
    )

    raw_units = parsed.get("units")
    if not isinstance(raw_units, list) or not raw_units:
        raise NoUnitsFound(
            "No unit headings could be found in this document, so SEMAURA could not build the syllabus. "
            "Check that the PDF contains UNIT I, UNIT II… headings, or retry with a clearer copy."
        )
    if len(raw_units) > MAX_UNITS:
        _add_warning(
            warnings,
            f"Only the first {MAX_UNITS} units were kept; the document appears to contain {len(raw_units)}.",
        )
        raw_units = raw_units[:MAX_UNITS]
        requires_verification = True

    units: list[dict[str, Any]] = []
    seen_numbers: dict[int, int] = {}

    for position, raw_unit in enumerate(raw_units):
        if not isinstance(raw_unit, dict):
            continue

        number = _unit_number(raw_unit.get("unit_number")) or position + 1
        if number in seen_numbers:
            _add_warning(
                warnings,
                f"Unit {number} appears more than once in the document. Both were kept — check the numbering.",
            )
            requires_verification = True
        seen_numbers[number] = seen_numbers.get(number, 0) + 1

        title = _clean_trailing_amount(_tidy_title(str(raw_unit.get("unit_title") or raw_unit.get("title") or "")))
        unit_needs_verification = False
        if not title:
            title = f"Unit {number}"
            unit_needs_verification = True
            requires_verification = True
            _add_warning(
                warnings,
                f"Unit {number} has no readable title. Add the title from your syllabus.",
            )
        elif not _grounded(title, searchable):
            unit_needs_verification = True
            requires_verification = True
            _add_warning(
                warnings,
                f"The title for Unit {number} could not be matched to the document text. Check it.",
            )

        raw_topics = raw_unit.get("topics")
        if not isinstance(raw_topics, list):
            raw_topics = []

        topics: list[dict[str, Any]] = []
        seen_topics: set[str] = set()
        ungrounded_in_unit = 0

        for raw_topic in raw_topics:
            name_value = _strip_topic_marker(_topic_name(raw_topic))
            if not name_value or _is_junk_topic(name_value, code):
                continue
            name_value = _clean_trailing_amount(name_value)
            if len(name_value) < 3:
                continue
            key = name_value.lower()
            if key in seen_topics:
                continue
            seen_topics.add(key)

            needs_review = False
            if not _grounded(name_value, searchable):
                needs_review = True
                ungrounded_in_unit += 1

            raw_subtopics = raw_topic.get("subtopics") if isinstance(raw_topic, dict) else []
            if not isinstance(raw_subtopics, list):
                raw_subtopics = []
            subtopics: list[str] = []
            for raw_sub in raw_subtopics:
                sub_value = _strip_topic_marker(_subtopic_name(raw_sub))
                if not sub_value or _is_junk_topic(sub_value, code):
                    continue
                sub_value = _clean_trailing_amount(sub_value)
                if len(sub_value) < 3 or sub_value.lower() in {item.lower() for item in subtopics}:
                    continue
                if len(subtopics) >= MAX_SUBTOPICS_PER_TOPIC:
                    break
                if not _grounded(sub_value, searchable):
                    needs_review = True
                subtopics.append(sub_value[:240])

            topics.append(
                {
                    "name": name_value[:240],
                    "needs_review": needs_review,
                    "subtopics": subtopics,
                }
            )

            if len(topics) >= MAX_TOPICS_PER_UNIT:
                _add_warning(
                    warnings,
                    f"Unit {number} lists more than {MAX_TOPICS_PER_UNIT} topics; only the first "
                    f"{MAX_TOPICS_PER_UNIT} were kept.",
                )
                requires_verification = True
                break

        if ungrounded_in_unit:
            requires_verification = True
            _add_warning(
                warnings,
                f"{ungrounded_in_unit} item(s) in Unit {number} could not be matched to the document text. "
                "Check or remove them.",
            )
        if not topics:
            unit_needs_verification = True
            requires_verification = True
            _add_warning(
                warnings,
                f"No topics could be read for Unit {number}. Add them from your syllabus.",
            )

        units.append(
            {
                "unit_number": number,
                "unit_title": title[:180],
                "needs_verification": unit_needs_verification,
                "topics": topics,
            }
        )

    if not units:
        raise NoUnitsFound(
            "Unit headings were found, but the topics under them could not be read. "
            "Retry with a clearer PDF or a text-based syllabus."
        )

    numbers = sorted(seen_numbers)
    missing = [number for number in range(1, max(numbers) + 1) if number not in seen_numbers]
    if missing:
        labels = ", ".join(f"Unit {number}" for number in missing)
        _add_warning(
            warnings,
            f"Unit numbering skips {labels}. Check that no unit was missed in the upload.",
        )
        requires_verification = True

    has_content = any(unit["topics"] for unit in units)
    if not has_content:
        raise NoUnitsFound(
            "No topics could be read from this document. Check that the PDF is the syllabus itself, "
            "then retry the upload."
        )

    return {
        "subject": name,
        "subject_code": code,
        "objectives": objectives,
        "outcomes": outcomes,
        "reference_books": reference_books,
        "units": units,
        "warnings": _trim_warnings(warnings),
        "requires_verification": requires_verification,
    }


def validate_units_edit(units: Any) -> list[dict[str, Any]]:
    if not isinstance(units, list) or not units:
        raise ValidationError("Keep at least one unit, or remove the document instead.")
    if len(units) > MAX_UNITS:
        raise ValidationError(f"A syllabus can hold at most {MAX_UNITS} units.")

    prepared: list[dict[str, Any]] = []
    for unit_position, raw_unit in enumerate(units):
        if not isinstance(raw_unit, dict):
            raise ValidationError("A unit in the request was not readable.")
        title = _text(raw_unit.get("title") or raw_unit.get("unitTitle"))[:180] or f"Unit {unit_position + 1}"
        unit_number = raw_unit.get("unit_number")
        if unit_number is None:
            unit_number = raw_unit.get("unitNumber")
        number = _unit_number(unit_number) or unit_position + 1
        raw_topics = raw_unit.get("topics")
        if raw_topics is None:
            raw_topics = []
        if not isinstance(raw_topics, list):
            raise ValidationError(f"The topics for Unit {number} were not readable.")
        topics: list[dict[str, Any]] = []
        for topic_position, raw_topic in enumerate(raw_topics):
            if not isinstance(raw_topic, dict):
                raise ValidationError(f"A topic in Unit {number} was not readable.")
            name = _text(raw_topic.get("name"))
            if not name:
                raise ValidationError(f"Every topic in Unit {number} needs a name.")
            status = raw_topic.get("status")
            if status not in {"not-started", "learning", "completed"}:
                status = "not-started"
            raw_subtopics = raw_topic.get("subtopics")
            if raw_subtopics is None:
                raw_subtopics = []
            if not isinstance(raw_subtopics, list):
                raise ValidationError(f"The subtopics of “{name[:40]}” were not readable.")
            subtopics: list[str] = []
            for raw_sub in raw_subtopics:
                sub_value = _text(raw_sub if isinstance(raw_sub, str) else raw_sub.get("name") if isinstance(raw_sub, dict) else "")
                if sub_value and sub_value.lower() not in {item.lower() for item in subtopics}:
                    subtopics.append(sub_value[:240])
            if len(subtopics) > MAX_SUBTOPICS_PER_TOPIC:
                raise ValidationError(f"“{name[:40]}” has too many subtopics.")
            topics.append(
                {
                    "id": str(raw_topic.get("id") or "")[:80],
                    "name": name[:240],
                    "status": status,
                    "position": topic_position,
                    "subtopics": subtopics,
                }
            )
        if len(topics) > MAX_TOPICS_PER_UNIT:
            raise ValidationError(f"Unit {number} has too many topics.")
        prepared.append(
            {
                "id": str(raw_unit.get("id") or "")[:80],
                "unit_number": number,
                "title": title,
                "topics": topics,
            }
        )
    return prepared
