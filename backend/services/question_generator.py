"""Important-question practice for one unit or the whole subject."""

from __future__ import annotations

import hashlib
from typing import Any

from config import AI_CACHE_ENABLED, AI_TOKENS_QUESTIONS
from errors import AiMalformedResponse
from models import study as study_model
from services import ai_service
from services.answer_generator import SOURCE_TYPE
from services.context_service import UnitContext

QUESTION_GROUPS = [
    ("2 Marks", 6, "short conceptual or definition questions"),
    ("8 Marks", 4, "explanation and application questions"),
    ("16 Marks", 3, "full-length analytical questions"),
]


def _cache_key(ctx: UnitContext) -> str:
    return hashlib.sha256(f"v1|questions|{ctx.fingerprint()}".encode("utf-8")).hexdigest()[:32]


def generate_questions(ctx: UnitContext, *, regenerate: bool = False) -> dict[str, Any]:
    mode = "questions"
    cache_key = _cache_key(ctx)
    unit_id = ctx.selected_unit_id

    if AI_CACHE_ENABLED and not regenerate:
        row = study_model.get_generated(ctx.subject_id, "", unit_id, mode, cache_key)
        if row:
            payload = study_model.generated_response(row, cached=True)
            if payload["sections"]:
                payload["unitNumber"] = (
                    ctx.selected_unit["number"] if ctx.selected_unit else None
                )
                payload["unitTitle"] = (
                    ctx.selected_unit["title"] if ctx.selected_unit else "All units"
                )
                payload["topicTitle"] = None
                return payload

    counts = "\n".join(
        f"- {marks}: {count} {description}" for marks, count, description in QUESTION_GROUPS
    )
    task = (
        f"TASK: Write practice questions for {ctx.scope_label}.\n"
        "Cover every topic in that scope, not just the first few. Do not repeat the same idea in two "
        "questions. Mix conceptual questions (definitions, differences, short explanations) with "
        "application questions (worked problems, algorithms, architecture, comparisons).\n"
        f"Create this many questions:\n{counts}\n"
        "For every question add a one-sentence \"why\" explaining what practising it strengthens, "
        "written for the student.\n"
        "These are AI-generated practice questions based on the syllabus topics. They are not past "
        "paper questions and not predictions of the examination.\n"
        "Return JSON shaped like "
        '{"title": "practice title", "groups": [{"marks": "2 Marks", "items": '
        '[{"question": "", "why": ""}]}], "warnings": []}.'
    )

    raw = ai_service.complete_json(
        [
            {"role": "system", "content": ai_service.TUTOR_SYSTEM},
            {"role": "user", "content": f"{ctx.prompt_block()}\n\n{ai_service.BLOCK_JSON_SPEC}\n\n{task}"},
        ],
        max_tokens=AI_TOKENS_QUESTIONS,
    )

    groups: list[dict[str, Any]] = []
    for entry in raw.get("groups") or []:
        if not isinstance(entry, dict):
            continue
        marks = ai_service._text(entry.get("marks"), 40) or "Practice"
        items: list[dict[str, str]] = []
        for item in (entry.get("items") or [])[:10]:
            if not isinstance(item, dict):
                continue
            question = ai_service._text(item.get("question"), 600)
            why = ai_service._text(item.get("why"), 600)
            if question:
                items.append({"question": question, "why": why})
        if items:
            groups.append({"marks": marks, "items": items})

    if not groups:
        raise AiMalformedResponse(
            "The AI did not return readable practice questions. Try generating them again."
        )

    title = ai_service._text(raw.get("title"), 160) or f"Important questions · {ctx.scope_label}"
    warnings = ai_service.collect_warnings(
        raw.get("warnings"),
        source_warnings_for_questions(ctx),
    )
    sections: list[dict[str, Any]] = [
        {
            "heading": "How to use these questions",
            "blocks": [
                {
                    "kind": "callout",
                    "label": "AI-generated practice",
                    "text": (
                        f"These questions are generated from the topics in {ctx.scope_label}. "
                        "They are not past paper questions and not predictions of your examination. "
                        "Write full answers in 2-mark, 8-mark or 16-mark mode, then check them against "
                        "your textbook."
                    ),
                }
            ],
        }
    ]
    for group in groups:
        sections.append(
            {
                "heading": f"{group['marks']} questions",
                "blocks": [{"kind": "questionSet", "groups": [group]}],
            }
        )

    row = study_model.save_generated(
        subject_id=ctx.subject_id,
        topic_id="",
        unit_id=unit_id,
        mode=mode,
        cache_key=cache_key,
        title=title,
        payload={"title": title, "sections": sections},
        source_type=SOURCE_TYPE,
        warnings=warnings,
    )
    payload = study_model.generated_response(row, cached=False)
    payload["unitNumber"] = ctx.selected_unit["number"] if ctx.selected_unit else None
    payload["unitTitle"] = ctx.selected_unit["title"] if ctx.selected_unit else "All units"
    payload["topicTitle"] = None
    return payload


def source_warnings_for_questions(ctx: UnitContext) -> list[str]:
    warnings = [
        "Unit titles and topic names come from your uploaded syllabus. The questions themselves are "
        "AI-generated practice built from those topics."
    ]
    if not (ctx.objectives or ctx.outcomes):
        warnings.append(
            "Your upload lists topic names only, so questions stay at the level the topic names support."
        )
    warnings.append(
        "These questions are not past paper questions and not predictions of your examination."
    )
    return warnings
