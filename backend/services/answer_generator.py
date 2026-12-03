"""Concept explanations and 2/8/16-mark answers."""

from __future__ import annotations

import hashlib
from typing import Any

from config import (
    AI_CACHE_ENABLED,
    AI_TOKENS_16_MARK,
    AI_TOKENS_2_MARK,
    AI_TOKENS_8_MARK,
    AI_TOKENS_EXPLAIN,
)
from errors import AiMalformedResponse
from models import study as study_model
from services import ai_service
from services.context_service import TopicContext

SOURCE_TYPE = "general_ai_knowledge"

ANSWER_MODES: dict[str, dict[str, Any]] = {
    "2_mark": {
        "label": "2-mark answer",
        "max_tokens": AI_TOKENS_2_MARK,
        "structure": [
            "Definition — the direct definition in one or two sentences.",
            "Two essential points — the two points an examiner looks for, or one short example.",
        ],
        "note": "Keep it tight: definition plus two points, nothing else.",
    },
    "8_mark": {
        "label": "8-mark answer",
        "max_tokens": AI_TOKENS_8_MARK,
        "structure": [
            "Introduction — why the topic matters in this unit.",
            "Definition — the key terms.",
            "Explanation — the main body, with the mechanisms or reasoning.",
            "Working — the steps, derivation or algorithm, when the subject has one.",
            "Example or diagram — one concrete worked example.",
            "Advantages and applications — where it is used and what it buys.",
            "Conclusion — one or two sentences that tie it back to the question.",
        ],
        "note": "No padding: every section must carry content the question needs.",
    },
    "16_mark": {
        "label": "16-mark answer",
        "max_tokens": AI_TOKENS_16_MARK,
        "structure": [
            "Introduction — frame the question and the scope of the answer.",
            "Definition — precise definitions of the key terms.",
            "Detailed explanation — the theory, with causes and consequences.",
            "Classification or architecture — how the parts are organised, when applicable.",
            "Diagram — a text diagram that shows the structure or flow.",
            "Working or algorithm — the full procedure, derivation or pseudocode.",
            "Step-by-step example — a complete worked example.",
            "Advantages — what the approach gives you.",
            "Applications — where it is used in practice.",
            "Limitations — where it breaks down or what it costs.",
            "Conclusion — a short judgement, not a summary of the summary.",
        ],
        "note": (
            "Adapt the sections to the subject: for programming include code and output, for "
            "mathematics include formulas and derivations, for theory include architecture. "
            "Do not add irrelevant sections just to reach a length."
        ),
    },
}

EXPLAIN_STRUCTURE = [
    "Introduction — what the concept is, in one or two sentences.",
    "Definition — the basic definition a student should memorise.",
    "Why it is needed — the problem it solves in this subject.",
    "Detailed explanation — the full explanation, step by step.",
    "How it works — the mechanism, procedure or reasoning.",
    "Step-by-step example — one concrete solved example.",
    "Diagram or visual explanation — a short text diagram when the idea has structure or flow.",
    "Advantages and limitations — what it gives and where it fails.",
    "Real-world applications — where it is used.",
    "Important points to remember — the exam-critical facts.",
    "Quick understanding check — one short question with its answer.",
]

EXPLAIN_ADAPTATION = (
    "Adapt the structure to the discipline: mathematics needs formulas, derivations and a solved "
    "problem; programming needs logic, code and expected output; computer science theory needs "
    "architecture, working and diagrams; machine learning needs intuition, workflow and formulas. "
    "Write in simple, technically correct English by default."
)


def source_warnings(ctx: TopicContext) -> list[str]:
    warnings = [
        "Unit titles, topic names and course objectives come from your uploaded syllabus. "
        "The explanation itself is general educational knowledge, not your professor's notes."
    ]
    if not ctx.has_course_detail:
        warnings.append(
            "Your upload lists topic names only, so the depth here comes from general knowledge. "
            "Check it against your prescribed textbook."
        )
    warnings.append(
        "Confirm definitions, formulas and mark allocations with your course instructor or textbook."
    )
    return warnings


def _cache_key(ctx: TopicContext, mode: str) -> str:
    return hashlib.sha256(f"v1|{mode}|{ctx.fingerprint()}".encode("utf-8")).hexdigest()[:32]


def _cached_payload(
    row: dict[str, Any] | None,
    *,
    ctx: TopicContext,
    mode: str,
) -> dict[str, Any] | None:
    if not row:
        return None
    payload = study_model.generated_response(row, cached=True)
    payload["unitNumber"] = ctx.unit_number
    payload["unitTitle"] = ctx.unit_title
    payload["topicTitle"] = ctx.topic_title
    if not payload["sections"]:
        return None
    return payload


def _finish(
    *,
    ctx: TopicContext,
    mode: str,
    title: str,
    sections: list[dict[str, Any]],
    warnings: list[str],
    cached: bool,
) -> dict[str, Any]:
    row = study_model.save_generated(
        subject_id=ctx.subject_id,
        topic_id=ctx.topic_id,
        unit_id="",
        mode=mode,
        cache_key=_cache_key(ctx, mode),
        title=title,
        payload={"title": title, "sections": sections},
        source_type=SOURCE_TYPE,
        warnings=warnings,
    )
    payload = study_model.generated_response(row, cached=cached)
    payload["unitNumber"] = ctx.unit_number
    payload["unitTitle"] = ctx.unit_title
    payload["topicTitle"] = ctx.topic_title
    return payload


def _messages(system: str, task: str, ctx: TopicContext) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": system},
        {
            "role": "user",
            "content": f"{ctx.prompt_block()}\n\n{ai_service.BLOCK_JSON_SPEC}\n\n{task}",
        },
    ]


def _sections_from(
    raw: dict[str, Any],
    *,
    ctx: TopicContext,
    mode_label: str,
) -> tuple[str, list[dict[str, Any]], list[str]]:
    sections = ai_service.normalize_sections(raw.get("sections"))
    if not sections:
        raise AiMalformedResponse(
            f"The AI did not return readable sections for this {mode_label}. Try generating again."
        )
    title = ai_service._text(raw.get("title"), 160) or ctx.topic_title
    extra = ai_service.collect_warnings(raw.get("warnings"), source_warnings(ctx))
    return title, sections, extra


def generate_explanation(ctx: TopicContext, *, regenerate: bool = False) -> dict[str, Any]:
    mode = "explain"
    if AI_CACHE_ENABLED and not regenerate:
        cached = _cached_payload(
            study_model.get_generated(ctx.subject_id, ctx.topic_id, "", mode, _cache_key(ctx, mode)),
            ctx=ctx,
            mode=mode,
        )
        if cached:
            return cached

    task = (
        f"TASK: Teach the topic \"{ctx.topic_title}\" as a complete concept lesson.\n"
        "Use exactly this section order, one heading each:\n"
        + "\n".join(f"{index}. {entry}" for index, entry in enumerate(EXPLAIN_STRUCTURE, start=1))
        + "\n\n"
        + EXPLAIN_ADAPTATION
        + "\nReturn JSON shaped like "
        '{"title": "topic title", "sections": [{"heading": "", "blocks": []}], "warnings": []}.'
    )
    raw = ai_service.complete_json(
        _messages(ai_service.TUTOR_SYSTEM, task, ctx),
        max_tokens=AI_TOKENS_EXPLAIN,
    )
    title, sections, warnings = _sections_from(raw, ctx=ctx, mode_label="concept lesson")
    return _finish(ctx=ctx, mode=mode, title=title, sections=sections, warnings=warnings, cached=False)


def generate_answer(ctx: TopicContext, marks: int, *, regenerate: bool = False) -> dict[str, Any]:
    mode = f"{marks}_mark"
    if mode not in ANSWER_MODES:
        raise ValueError(f"Unsupported marks: {marks}")
    spec = ANSWER_MODES[mode]

    if AI_CACHE_ENABLED and not regenerate:
        cached = _cached_payload(
            study_model.get_generated(ctx.subject_id, ctx.topic_id, "", mode, _cache_key(ctx, mode)),
            ctx=ctx,
            mode=mode,
        )
        if cached:
            return cached

    task = (
        f"TASK: Write a {spec['label']} for the question \"{ctx.topic_title}\". "
        "Use this section structure, adapting each heading to the subject:\n"
        + "\n".join(f"{index}. {entry}" for index, entry in enumerate(spec["structure"], start=1))
        + "\n\n"
        + spec["note"]
        + " The unit and topic names come from the uploaded syllabus; the answer structure is general "
        "examination guidance, not a university-approved model answer."
        "\nReturn JSON shaped like "
        '{"title": "answer title", "sections": [{"heading": "", "blocks": []}], "warnings": []}.'
    )
    raw = ai_service.complete_json(
        _messages(ai_service.TUTOR_SYSTEM, task, ctx),
        max_tokens=spec["max_tokens"],
    )
    title, sections, warnings = _sections_from(raw, ctx=ctx, mode_label=spec["label"])
    return _finish(ctx=ctx, mode=mode, title=title, sections=sections, warnings=warnings, cached=False)
