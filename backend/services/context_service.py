"""Turn the stored syllabus into the context every tutor prompt shares.

The syllabus decides which unit, topic and subtopic a request belongs to. The
prompts say explicitly that the explanation is general educational knowledge.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

from errors import NotFound, ValidationError
from models import syllabus as syllabus_model

MAX_UNIT_TOPICS = 120
MAX_LIST_ITEMS = 12
MAX_PROMPT_CHARS = 7000


def _clean_items(raw: Any, limit: int = MAX_LIST_ITEMS, length: int = 240) -> list[str]:
    if not isinstance(raw, list):
        return []
    items: list[str] = []
    for entry in raw[:limit]:
        if isinstance(entry, dict):
            text = str(entry.get("name") or entry.get("title") or entry.get("text") or "").strip()
        else:
            text = str(entry or "").strip()
        if text:
            items.append(text[:length])
    return items


def _line(label: str, value: str) -> str:
    return f"{label}: {value}" if value else ""


def _join_lines(lines: list[str]) -> str:
    return "\n".join(line for line in lines if line)[:MAX_PROMPT_CHARS]


@dataclass
class TopicContext:
    subject_id: str
    subject_name: str
    subject_code: str
    semester: str
    exam_date: str
    discipline: str
    document_filename: str
    unit_id: str
    unit_number: int
    unit_title: str
    topic_id: str
    topic_title: str
    subtopics: list[str] = field(default_factory=list)
    unit_topics: list[str] = field(default_factory=list)
    objectives: list[str] = field(default_factory=list)
    outcomes: list[str] = field(default_factory=list)
    reference_books: list[str] = field(default_factory=list)

    @property
    def has_course_detail(self) -> bool:
        return bool(self.objectives or self.outcomes or self.reference_books)

    def prompt_block(self) -> str:
        lines = [
            f"SUBJECT: {self.subject_name}"
            + (f" ({self.subject_code})" if self.subject_code else "")
            + (f" · Semester {self.semester}" if self.semester else ""),
            _line("EXAM DATE", self.exam_date),
            _line("DISCIPLINE", self.discipline),
            "",
            f"UNIT {self.unit_number} · {self.unit_title}",
            f"SELECTED TOPIC: {self.topic_title}",
            _line("SUBTOPICS", "; ".join(self.subtopics)),
            "",
            _line(
                "UNIT TOPICS (from the uploaded syllabus)",
                "; ".join(self.unit_topics[:MAX_UNIT_TOPICS]),
            ),
            _line("COURSE OBJECTIVES", "; ".join(self.objectives)),
            _line("COURSE OUTCOMES", "; ".join(self.outcomes)),
            _line("REFERENCE BOOKS", "; ".join(self.reference_books)),
            _line("SYLLABUS DOCUMENT", self.document_filename),
            "",
            "The unit structure and topic names above come from the student's uploaded syllabus.",
            "The syllabus does not contain explanations or model answers; write those from general",
            "educational knowledge and say so. Do not invent extra syllabus topics.",
        ]
        return _join_lines(lines)

    def fingerprint(self) -> str:
        parts = [
            self.subject_id,
            self.subject_name,
            self.subject_code,
            self.unit_id,
            str(self.unit_number),
            self.unit_title,
            self.topic_id,
            self.topic_title,
            "|".join(self.subtopics),
            "|".join(self.unit_topics[:MAX_UNIT_TOPICS]),
            "|".join(self.objectives),
        ]
        return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:32]


@dataclass
class UnitContext:
    subject_id: str
    subject_name: str
    subject_code: str
    semester: str
    exam_date: str
    discipline: str
    document_filename: str
    objectives: list[str] = field(default_factory=list)
    outcomes: list[str] = field(default_factory=list)
    reference_books: list[str] = field(default_factory=list)
    units: list[dict[str, Any]] = field(default_factory=list)
    selected_unit_id: str = ""

    @property
    def selected_unit(self) -> dict[str, Any] | None:
        if not self.selected_unit_id:
            return None
        for unit in self.units:
            if unit["id"] == self.selected_unit_id:
                return unit
        return None

    @property
    def scope_label(self) -> str:
        unit = self.selected_unit
        if unit:
            return f"Unit {unit['number']} · {unit['title']}"
        return "the entire subject (all units)"

    def prompt_block(self) -> str:
        lines = [
            f"SUBJECT: {self.subject_name}"
            + (f" ({self.subject_code})" if self.subject_code else "")
            + (f" · Semester {self.semester}" if self.semester else ""),
            _line("EXAM DATE", self.exam_date),
            _line("DISCIPLINE", self.discipline),
            f"QUESTION SCOPE: {self.scope_label}",
            "",
        ]
        for unit in self.units:
            if self.selected_unit_id and unit["id"] != self.selected_unit_id:
                continue
            topics = "; ".join(unit["topics"][:MAX_UNIT_TOPICS])
            lines.append(f"UNIT {unit['number']} · {unit['title']}: {topics}")
            if unit.get("subtopics"):
                lines.append(f"  Subtopics: {'; '.join(unit['subtopics'][:MAX_UNIT_TOPICS])}")
        lines.extend(
            [
                "",
                _line("COURSE OBJECTIVES", "; ".join(self.objectives)),
                _line("COURSE OUTCOMES", "; ".join(self.outcomes)),
                _line("SYLLABUS DOCUMENT", self.document_filename),
                "",
                "Base every question on the topics listed for this scope. Do not add topics that are",
                "not in the syllabus above.",
            ]
        )
        return _join_lines(lines)

    def fingerprint(self) -> str:
        parts = [
            self.subject_id,
            self.subject_name,
            self.selected_unit_id or "all",
            "|".join(self.objectives),
            "|".join(unit["id"] + unit["title"] for unit in self.units),
        ]
        return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:32]


def _payload_or_raise(subject_id: str) -> dict[str, Any]:
    payload = syllabus_model.subject_payload(subject_id)
    if not payload:
        raise NotFound("That subject no longer exists. Upload the syllabus again or pick another subject.")
    return payload


def _subject_fields(payload: dict[str, Any]) -> dict[str, Any]:
    subject = payload["subject"]
    document = payload.get("document") or {}
    return {
        "subject_id": subject["id"],
        "subject_name": subject["name"],
        "subject_code": subject.get("code") or "",
        "semester": subject.get("semester") or "",
        "exam_date": subject.get("examDate") or "",
        "discipline": subject.get("discipline") or "",
        "document_filename": document.get("filename") or "",
        "objectives": _clean_items(payload.get("objectives")),
        "outcomes": _clean_items(payload.get("outcomes")),
        "reference_books": _clean_items(payload.get("referenceBooks")),
    }


def load_topic_context(subject_id: str, topic_id: str) -> TopicContext:
    payload = _payload_or_raise(subject_id)
    for unit in payload.get("units") or []:
        for topic in unit.get("topics") or []:
            if topic.get("id") != topic_id:
                continue
            return TopicContext(
                **_subject_fields(payload),
                unit_id=unit["id"],
                unit_number=int(unit["unitNumber"]),
                unit_title=unit["unitTitle"],
                topic_id=topic["id"],
                topic_title=topic["name"],
                subtopics=[entry["name"] for entry in topic.get("subtopics") or [] if entry.get("name")],
                unit_topics=[entry["name"] for entry in unit.get("topics") or [] if entry.get("name")],
            )
    raise NotFound("That topic is not part of this subject. Refresh the syllabus and pick the topic again.")


def load_unit_context(
    subject_id: str,
    unit_id: str | None = None,
    unit_number: int | None = None,
) -> UnitContext:
    payload = _payload_or_raise(subject_id)
    raw_units = payload.get("units") or []
    if not raw_units:
        raise ValidationError("This syllabus has no units yet. Check the extracted syllabus first.")

    units = [
        {
            "id": unit["id"],
            "number": int(unit["unitNumber"]),
            "title": unit["unitTitle"],
            "topics": [topic["name"] for topic in unit.get("topics") or [] if topic.get("name")],
            "subtopics": [
                entry["name"]
                for topic in unit.get("topics") or []
                for entry in topic.get("subtopics") or []
                if entry.get("name")
            ],
        }
        for unit in raw_units
    ]

    selected = ""
    if unit_id:
        if not any(unit["id"] == unit_id for unit in units):
            raise ValidationError("That unit is not part of this subject. Refresh and pick it again.")
        selected = unit_id
    elif unit_number:
        match = next((unit for unit in units if unit["number"] == int(unit_number)), None)
        if not match:
            raise ValidationError("That unit number is not part of this subject.")
        selected = match["id"]

    return UnitContext(**_subject_fields(payload), units=units, selected_unit_id=selected)
