"""Turn syllabus text into structured units and topics.

Primary path: an OpenAI-compatible chat completions call that returns JSON.
Fallback path: local pattern analysis of the PDF text. The fallback never
invents content — it only reads what the headings and lists contain — and every
result is flagged for the student to verify.
"""

from __future__ import annotations

import json
import re
import socket
import urllib.error
import urllib.request
from typing import Any

from config import (
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_CHUNK_CHARS,
    LLM_MAX_CHUNKS,
    LLM_MODEL,
    LLM_TIMEOUT_SECONDS,
)
from errors import AiParseFailure, AiTimeout, AiUnavailable, NoUnitsFound

ROMAN_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}

UNIT_RE = re.compile(
    r"^\s*(?:UNIT|MODULE)\s*[-–—:.]?\s*([IVXLCDM]{1,5}|\d{1,2})\b\s*[.:\-–—]?\s*(.*)$",
    re.IGNORECASE,
)
STOP_RE = re.compile(
    r"^\s*(?:TOTAL|TEXT\s*BOOKS?|REFERENCES?|REFERENCE\s*BOOKS?|COURSE\s+OUTCOMES?|"
    r"COURSE\s+OBJECTIVES?|ASSESSMENT|EXAMINATION|QUESTION\s+PAPER|CO\s*[-/]?\s*PO)\b",
    re.IGNORECASE,
)
SECTION_STOP_RE = re.compile(
    r"^\s*(?:UNIT|MODULE|TOTAL|TEXT\s*BOOKS?|REFERENCES?|REFERENCE\s+BOOKS?|"
    r"COURSE\s+OUTCOMES?|COURSE\s+OBJECTIVES?|ASSESSMENT|EXAMINATION|QUESTION\s+PAPER)\b",
    re.IGNORECASE,
)
PAGE_RE = re.compile(r"^(?:page|pg|p)\.?\s*\d{1,4}$", re.IGNORECASE)
SUBTOPIC_LETTER_RE = re.compile(r"^(?:[a-z]\)|\([a-z]\)|[ivx]+\.)\s+\S", re.IGNORECASE)
SEPARATOR_RE = re.compile(r"\s+[–—]\s+|\s+-\s+|\s*•\s*|\s+·\s+")
MARKER_RE = re.compile(r"^\s*(?:[-–—•·*]|\d{1,2}[.)]|[a-zA-Z][.)])\s+")
CODE_RE = re.compile(r"\b([A-Z]{2,4})\s?[- ]?\s?(\d{3,4})\b")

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

SUBJECT_REJECT_RE = re.compile(
    r"^(?:B\.?\s?TECH|B\.?\s?E\.?|ANNA UNIVERSITY|UNIVERSITY|DEPARTMENT|"
    r"REGULATIONS?|SEMESTER|AFFILIATED|CHOICE BASED|VISION|MISSION|PROGRAMME|PROGRAM)",
    re.IGNORECASE,
)
SUBJECT_KEYWORD_RE = re.compile(
    r"\b(?:objectives?|outcomes?|pre-?requisites?|books?|references?|hours?|credits?|code|title|regulation)\b",
    re.IGNORECASE,
)

SYSTEM_PROMPT = (
    "You extract syllabus structure from university course syllabus text. "
    "Reply with a single JSON object and nothing else."
)

USER_PROMPT = """Read the syllabus text below and return its real structure.

Rules:
- Use only what the text says. Never invent topics, never add your own examples.
- Copy unit titles, topic and subtopic names in the document's own wording.
- unit_number is the number printed in the document (1, 2, 3, ...), in order.
- Put listed topics in "topics". If the text clearly nests sub-points under a topic, put them in "subtopics".
- Ignore page numbers, course codes, credit/hour counts (L T P C, 45 PERIODS), and table-of-contents dots.
- Never merge separate units. Never drop a unit because it looks empty.
- If a part is unreadable, leave it out rather than guessing, and say so in "notes".
- Empty arrays are correct when the document has no such section.

Return exactly this JSON shape:
{
  "subject": "subject title exactly as written, or empty string",
  "subject_code": "code like CS3401, or empty string",
  "objectives": ["course objective lines"],
  "outcomes": ["course outcome lines"],
  "reference_books": ["text book and reference lines"],
  "units": [
    {
      "unit_number": 1,
      "unit_title": "unit title from the document",
      "topics": [
        {"topic_name": "topic from the document", "subtopics": ["nested sub-point"]}
      ]
    }
  ],
  "notes": ["anything unclear about the structure"]
}"""


def _text(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", value).strip()


def _roman(value: str) -> int | None:
    raw = value.strip().upper()
    if raw.isdigit():
        return int(raw)
    if not raw or any(char not in ROMAN_VALUES for char in raw):
        return None
    total = 0
    previous = 0
    for char in reversed(raw):
        current = ROMAN_VALUES[char]
        if current < previous:
            total -= current
        else:
            total += current
        previous = current
    return total


def _strip_marker(value: str) -> str:
    return MARKER_RE.sub("", value).strip(" .,;:–—•·-")


def _split_topics(line: str) -> list[str]:
    parts = [part.strip(" .,;:") for part in SEPARATOR_RE.split(line)]
    return [part for part in parts if part]


def _clean_trailing_amount(value: str) -> str:
    match = re.search(r"\s+(\d{1,3})\s*(?:periods?|hours?|hrs?)?\s*$", value, re.IGNORECASE)
    if match and len(value[: match.start()].strip()) >= 4:
        value = value[: match.start()].strip()
    return value.strip(" .,;:–—•·-")


def _smart_title(value: str) -> str:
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


def _tidy(value: str) -> str:
    value = _strip_marker(value)
    value = _clean_trailing_amount(value)
    if value.isupper():
        value = _smart_title(value)
    return value.strip()


def _junk(name: str, code: str) -> bool:
    value = name.strip(" .,;:-–—•·")
    lower = value.lower()
    if len(value) < 3 or not re.search(r"[A-Za-z]", value):
        return True
    if lower in {"l t p c", "ltpc", "l", "t", "p", "c", "total", "periods", "hours", "credits"}:
        return True
    if PAGE_RE.fullmatch(value) or re.fullmatch(r"\d{1,4}", value):
        return True
    if re.fullmatch(r"\d{1,3}\s*(?:periods?|hours?|marks?)", lower):
        return True
    if re.fullmatch(r"[ltpc](?:\s*[ltpc]){0,3}", lower):
        return True
    if re.fullmatch(r"(?:co|po)\s*\d{0,2}", lower):
        return True
    if re.match(r"^(?:total|periods?|hours?|marks?|credits?)\b", lower):
        return True
    if code and lower.replace(" ", "") == code.lower().replace(" ", ""):
        return True
    if re.fullmatch(r"[A-Z]{2,5}\s?[- ]?\s?\d{3,4}", value):
        return True
    return False


def _detect_code(lines: list[str]) -> str:
    for line in lines[:60]:
        for match in CODE_RE.finditer(line):
            code = f"{match.group(1)} {match.group(2)}"
            if not re.fullmatch(r"(?:19|20)\d{2}", match.group(2)):
                return code
    return ""


def _detect_subject(lines: list[str], code: str) -> str:
    candidates: list[tuple[int, int, str]] = []
    code_prefix = code.replace(" ", "").lower()
    for index, line in enumerate(lines[:60]):
        value = line.strip()
        if not 4 <= len(value) <= 100:
            continue
        upper = value.upper()
        if "L T P C" in upper or "LTPC" in upper or re.fullmatch(r"[\d\s.]+", value):
            continue
        if SUBJECT_REJECT_RE.match(value) or SUBJECT_KEYWORD_RE.search(value):
            continue
        if CODE_RE.fullmatch(value):
            continue
        if value.endswith((".", ";", ":")):
            continue
        words = value.split()
        if len(words) > 12:
            continue
        letters = sum(1 for char in value if char.isalpha())
        if letters < 4:
            continue
        uppercase_ratio = sum(1 for char in value if char.isupper()) / letters
        title_case = all(word[:1].isupper() for word in words if word[:1].isalpha())
        if uppercase_ratio < 0.6 and not title_case:
            continue

        # A heading like "CS3401 ARTIFICIAL INTELLIGENCE" is the strongest clue.
        stripped_line = value
        if code_prefix and value.replace(" ", "").lower().startswith(code_prefix):
            stripped_line = CODE_RE.sub("", value, count=1).strip(" -–—:")
        score = 0
        if index < 12:
            score += 2
        if uppercase_ratio > 0.85:
            score += 2
        if stripped_line != value:
            score += 3
        if re.search(r"\b(?:syllabus|course content|subject)\b", value, re.IGNORECASE):
            score -= 2
        candidates.append((score, index, stripped_line))

    if not candidates:
        return ""
    candidates.sort(key=lambda item: (-item[0], item[1]))
    return candidates[0][2]


def _section_items(lines: list[str], start_re: re.Pattern[str], limit: int = 10) -> list[str]:
    items: list[str] = []
    collecting = False
    for line in lines:
        stripped = line.strip()
        if not collecting:
            if start_re.search(stripped):
                collecting = True
            continue
        if SECTION_STOP_RE.search(stripped):
            break
        if not stripped:
            continue
        item = _strip_marker(stripped)
        if len(item) < 4 or PAGE_RE.fullmatch(item) or item.lower().startswith(("unit ", "module ")):
            continue
        if item.lower() in {existing.lower() for existing in items}:
            continue
        items.append(item[:300])
        if len(items) >= limit:
            break
    return items


def _is_subtopic_line(stripped: str, indent: int, has_topic: bool) -> bool:
    if not has_topic:
        return False
    if SUBTOPIC_LETTER_RE.match(stripped):
        return True
    return indent >= 2 and stripped[:1] in {"-", "•", "·", "*"}


def _heuristic_units(lines: list[str]) -> list[dict[str, Any]]:
    headings: list[tuple[int, re.Match[str]]] = []
    for index, line in enumerate(lines):
        match = UNIT_RE.match(line)
        if match:
            headings.append((index, match))
    if not headings:
        raise NoUnitsFound(
            "No unit headings were found in this document. SEMAURA looks for headings such as "
            "UNIT I, UNIT II or MODULE 1 and will not invent units when they are missing."
        )

    units: list[dict[str, Any]] = []
    for order, (index, match) in enumerate(headings):
        number = _roman(match.group(1))
        if number is None or number < 1:
            number = order + 1
        rest = match.group(2).strip()
        inline_topics = _split_topics(rest) if rest else []
        title = ""
        if inline_topics:
            title = _clean_trailing_amount(inline_topics[0])
            inline_topics = inline_topics[1:]
        title = _tidy(title) or f"Unit {number}"

        topics: list[dict[str, Any]] = []
        seen: set[str] = set()

        def add_topic(raw: str, subtopic: bool = False) -> None:
            name = _clean_trailing_amount(_strip_marker(raw))
            if _junk(name, ""):
                return
            if subtopic and topics:
                if name.lower() not in {existing.lower() for existing in topics[-1]["subtopics"]}:
                    topics[-1]["subtopics"].append(name[:240])
                return
            if name.lower() in seen:
                return
            seen.add(name.lower())
            topics.append({"topic_name": name[:240], "subtopics": []})

        for inline in inline_topics:
            add_topic(inline)

        body_end = headings[order + 1][0] if order + 1 < len(headings) else len(lines)
        for raw_line in lines[index + 1 : body_end]:
            if STOP_RE.match(raw_line):
                break
            stripped = raw_line.strip()
            if not stripped or PAGE_RE.fullmatch(stripped):
                continue
            indent = len(raw_line) - len(raw_line.lstrip())
            if _is_subtopic_line(stripped, indent, bool(topics)):
                add_topic(stripped, subtopic=True)
                continue
            for segment in _split_topics(stripped):
                add_topic(segment)

        units.append({"unit_number": number, "unit_title": title, "topics": topics})
    return units


def heuristic_parse(text: str, filename: str) -> dict[str, Any]:
    lines = [line for line in text.replace("\r\n", "\n").split("\n")]
    code = _detect_code(lines)
    units = _heuristic_units(lines)
    return {
        "subject": _detect_subject(lines, code),
        "subject_code": code,
        "objectives": _section_items(lines, re.compile(r"COURSE\s+OBJECTIVES?", re.IGNORECASE)),
        "outcomes": _section_items(lines, re.compile(r"COURSE\s+OUTCOMES?", re.IGNORECASE)),
        "reference_books": (
            _section_items(lines, re.compile(r"TEXT\s*BOOKS?", re.IGNORECASE))
            + _section_items(lines, re.compile(r"REFERENCES?|REFERENCE\s+BOOKS?", re.IGNORECASE))
        ),
        "units": units,
        "notes": ["Structure read directly from the document text and flagged for verification."],
    }


# --------------------------------------------------------------------------- #
# AI path
# --------------------------------------------------------------------------- #


def _chunks(text: str, limit: int) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    size = 0
    for line in text.split("\n"):
        if size + len(line) + 1 > limit and current:
            chunks.append("\n".join(current))
            current = []
            size = 0
        current.append(line)
        size += len(line) + 1
    if current:
        chunks.append("\n".join(current))
    return chunks


def _post(payload: dict[str, Any]) -> dict[str, Any]:
    request = urllib.request.Request(
        f"{LLM_BASE_URL}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {LLM_API_KEY}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=LLM_TIMEOUT_SECONDS) as response:
            return json.loads(response.read().decode("utf-8", "replace"))
    except socket.timeout as exc:
        raise AiTimeout(
            f"The AI analysis did not answer within {LLM_TIMEOUT_SECONDS} seconds."
        ) from exc
    except TimeoutError as exc:
        raise AiTimeout(
            f"The AI analysis did not answer within {LLM_TIMEOUT_SECONDS} seconds."
        ) from exc
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")
        except Exception:
            detail = ""
        if exc.code == 400 and "response_format" in detail:
            raise _RetryWithoutFormat() from exc
        if exc.code in {401, 403}:
            raise AiUnavailable("The AI provider rejected the API key in backend/.env.") from exc
        raise AiUnavailable(f"The AI provider answered with HTTP {exc.code}.") from exc
    except urllib.error.URLError as exc:
        if isinstance(getattr(exc, "reason", None), (TimeoutError, socket.timeout)):
            raise AiTimeout(
                f"The AI analysis did not answer within {LLM_TIMEOUT_SECONDS} seconds."
            ) from exc
        raise AiUnavailable("The AI provider could not be reached from this machine.") from exc
    except (ValueError, OSError) as exc:
        raise AiUnavailable("The AI provider response could not be read.") from exc


class _RetryWithoutFormat(Exception):
    pass


def _chat(host_prompt: str, text: str) -> dict[str, Any]:
    base = {
        "model": LLM_MODEL,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"{USER_PROMPT}\n\n---\n{host_prompt}\n---\nSYLLABUS TEXT:\n{text}"},
        ],
    }
    try:
        response = _post({**base, "response_format": {"type": "json_object"}})
    except _RetryWithoutFormat:
        response = _post(base)

    try:
        content = response["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise AiParseFailure("The AI response did not contain a message.") from exc
    if isinstance(content, list):
        content = "".join(str(part.get("text", "")) if isinstance(part, dict) else str(part) for part in content)
    if not isinstance(content, str) or not content.strip():
        raise AiParseFailure("The AI returned an empty response.")

    cleaned = content.strip()
    cleaned = re.sub(r"^```(?:json)?", "", cleaned, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"```$", "", cleaned).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end <= start:
        raise AiParseFailure("The AI response was not valid JSON.")
    try:
        parsed = json.loads(cleaned[start : end + 1])
    except ValueError as exc:
        raise AiParseFailure("The AI response was not valid JSON.") from exc
    if not isinstance(parsed, dict):
        raise AiParseFailure("The AI response did not contain a syllabus object.")
    return parsed


def _merge(chunks: list[dict[str, Any]]) -> dict[str, Any]:
    merged: dict[int, dict[str, Any]] = {}
    subject = ""
    code = ""
    objectives: list[str] = []
    outcomes: list[str] = []
    references: list[str] = []
    notes: list[str] = []

    def extend_unique(target: list[str], values: Any) -> None:
        if not isinstance(values, list):
            return
        for value in values:
            text = _text(value)
            if text and text.lower() not in {item.lower() for item in target}:
                target.append(text[:300])

    for part in chunks:
        if not subject:
            subject = _text(part.get("subject"))
        if not code:
            code = _text(part.get("subject_code"))
        extend_unique(objectives, part.get("objectives"))
        extend_unique(outcomes, part.get("outcomes"))
        raw_references = part.get("reference_books") or part.get("referenceBooks")
        extend_unique(references, raw_references)
        raw_notes = part.get("notes")
        if isinstance(raw_notes, str):
            raw_notes = [raw_notes]
        extend_unique(notes, raw_notes)

        for position, raw_unit in enumerate(part.get("units") or []):
            if not isinstance(raw_unit, dict):
                continue
            number = raw_unit.get("unit_number")
            if isinstance(number, int):
                unit_number = number
            else:
                unit_number = _roman(str(number)) or (max(merged) + 1 if merged else position + 1)
            if unit_number not in merged:
                merged[unit_number] = {
                    "unit_number": unit_number,
                    "unit_title": _text(raw_unit.get("unit_title") or raw_unit.get("title")),
                    "topics": [],
                }
            bucket = merged[unit_number]
            if not bucket["unit_title"]:
                bucket["unit_title"] = _text(raw_unit.get("unit_title") or raw_unit.get("title"))
            seen = {_text(topic.get("topic_name")).lower() for topic in bucket["topics"]}
            for raw_topic in raw_unit.get("topics") or []:
                if not isinstance(raw_topic, dict):
                    continue
                name = _text(raw_topic.get("topic_name") or raw_topic.get("name"))
                if not name or name.lower() in seen:
                    continue
                seen.add(name.lower())
                subtopics: list[str] = []
                for raw_sub in raw_topic.get("subtopics") or []:
                    label = _text(raw_sub if isinstance(raw_sub, str) else raw_sub.get("name") if isinstance(raw_sub, dict) else "")
                    if label and label.lower() not in {item.lower() for item in subtopics}:
                        subtopics.append(label[:240])
                bucket["topics"].append({"topic_name": name[:240], "subtopics": subtopics})

    return {
        "subject": subject,
        "subject_code": code,
        "objectives": objectives,
        "outcomes": outcomes,
        "reference_books": references,
        "units": [merged[number] for number in sorted(merged)],
        "notes": [*notes, "Structure identified by AI and flagged for student verification."],
    }


def parse(text: str, filename: str) -> dict[str, Any]:
    warnings: list[str] = []
    failure = ""

    if LLM_API_KEY:
        chunks = _chunks(text, LLM_CHUNK_CHARS)
        if len(chunks) > LLM_MAX_CHUNKS:
            warnings.append(
                f"This document is longer than {LLM_MAX_CHUNKS} analysis chunks. "
                "Only the first part was analysed; later pages were skipped. Verify the coverage."
            )
            chunks = chunks[:LLM_MAX_CHUNKS]
        parsed_chunks: list[dict[str, Any]] = []
        try:
            for index, chunk in enumerate(chunks):
                label = f"part {index + 1} of {len(chunks)}"
                parsed_chunks.append(_chat(f"Syllabus {label}", chunk))
            merged = _merge(parsed_chunks)
            if not merged["units"]:
                raise AiParseFailure("The AI returned no units.")
            return {"parsed": merged, "parser": "llm", "warnings": warnings}
        except (AiTimeout, AiUnavailable, AiParseFailure) as exc:
            failure = f"AI analysis failed: {exc}"
    else:
        failure = "No LLM_API_KEY is configured in backend/.env"

    try:
        parsed = heuristic_parse(text, filename)
    except NoUnitsFound as exc:
        if failure:
            raise NoUnitsFound(f"{exc} ({failure}.)") from exc
        raise
    warnings.insert(
        0,
        f"{failure}. SEMAURA read the structure with local text analysis instead. Please verify it.",
    )
    return {"parsed": parsed, "parser": "heuristic", "warnings": warnings}
