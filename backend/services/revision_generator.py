"""Compact last-minute revision for one topic."""

from __future__ import annotations

import hashlib
from typing import Any

from config import AI_CACHE_ENABLED, AI_TOKENS_REVISION
from errors import AiMalformedResponse
from models import study as study_model
from services import ai_service
from services.answer_generator import SOURCE_TYPE, source_warnings
from services.context_service import TopicContext

REVISION_STRUCTURE = [
    "Important definitions — terms with a one-line meaning.",
    "Key concepts — the ideas that carry the marks.",
    "Essential formulas and conditions — every formula with the condition under which it applies.",
    "Important keywords — the vocabulary to use in an answer.",
    "Algorithms and steps — the procedure in order.",
    "Frequently confused concepts — a table of pairs and how to tell them apart.",
    "Memory aids — short cues that recall the structure.",
    "Quick examples — one-line examples where they help.",
]


def generate_revision(ctx: TopicContext, *, regenerate: bool = False) -> dict[str, Any]:
    mode = "revision"
    cache_key = hashlib.sha256(f"v1|revision|{ctx.fingerprint()}".encode("utf-8")).hexdigest()[:32]

    if AI_CACHE_ENABLED and not regenerate:
        row = study_model.get_generated(ctx.subject_id, ctx.topic_id, "", mode, cache_key)
        if row:
            payload = study_model.generated_response(row, cached=True)
            if payload["sections"]:
                payload["unitNumber"] = ctx.unit_number
                payload["unitTitle"] = ctx.unit_title
                payload["topicTitle"] = ctx.topic_title
                return payload

    task = (
        f"TASK: Write last-minute revision notes for \"{ctx.topic_title}\".\n"
        "Use this section order:\n"
        + "\n".join(f"{index}. {entry}" for index, entry in enumerate(REVISION_STRUCTURE, start=1))
        + "\n\n"
        "Keep it compact and scannable, but do not drop an essential formula, condition or step to "
        "make the notes shorter. Use keywords for definitions and terms, equations for formulas, steps "
        "for algorithms, and a table for confused pairs.\n"
        "Return JSON shaped like "
        '{"title": "revision title", "sections": [{"heading": "", "blocks": []}], "warnings": []}.'
    )
    raw = ai_service.complete_json(
        [
            {"role": "system", "content": ai_service.TUTOR_SYSTEM},
            {"role": "user", "content": f"{ctx.prompt_block()}\n\n{ai_service.BLOCK_JSON_SPEC}\n\n{task}"},
        ],
        max_tokens=AI_TOKENS_REVISION,
    )

    sections = ai_service.normalize_sections(raw.get("sections"))
    if not sections:
        raise AiMalformedResponse(
            "The AI did not return readable revision notes. Try generating them again."
        )
    title = ai_service._text(raw.get("title"), 160) or f"Last-minute revision · {ctx.topic_title}"
    warnings = ai_service.collect_warnings(raw.get("warnings"), source_warnings(ctx))
    warnings.append(
        "This is a compressed revision sheet, not a replacement for the full explanation or answer."
    )

    row = study_model.save_generated(
        subject_id=ctx.subject_id,
        topic_id=ctx.topic_id,
        unit_id="",
        mode=mode,
        cache_key=cache_key,
        title=title,
        payload={"title": title, "sections": sections},
        source_type=SOURCE_TYPE,
        warnings=warnings,
    )
    payload = study_model.generated_response(row, cached=False)
    payload["unitNumber"] = ctx.unit_number
    payload["unitTitle"] = ctx.unit_title
    payload["topicTitle"] = ctx.topic_title
    return payload
