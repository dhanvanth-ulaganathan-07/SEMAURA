"""Conversations that stay inside the selected topic."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from config import (
    AI_TOKENS_CHAT,
    CHAT_HISTORY_LIMIT,
    CHAT_MESSAGE_MAX_CHARS,
)
from errors import AiMalformedResponse, NotFound, ValidationError
from models import study as study_model
from services import ai_service
from services.context_service import TopicContext, load_topic_context


def _title_for(ctx: TopicContext) -> str:
    stamp = datetime.now(timezone.utc).strftime("%d %b, %H:%M")
    return f"{ctx.topic_title} · {stamp}"[:180]


def _session_or_raise(client_id: str, session_id: str) -> dict[str, Any]:
    session = study_model.chat_session(client_id, session_id)
    if not session:
        raise NotFound("That conversation is not available for this study client.")
    return session


def create_session(client_id: str, subject_id: str, topic_id: str, title: str | None = None) -> dict[str, Any]:
    ctx = load_topic_context(subject_id, topic_id)
    session = study_model.create_chat_session(
        client_id=client_id,
        subject_id=ctx.subject_id,
        topic_id=ctx.topic_id,
        unit_id=ctx.unit_id,
        title=(title or "").strip()[:180] or _title_for(ctx),
    )
    return {
        "session": study_model.session_payload(session, 0),
        "messages": [],
    }


def list_sessions(client_id: str, subject_id: str, topic_id: str | None = None) -> dict[str, Any]:
    rows = study_model.list_chat_sessions(client_id, subject_id, topic_id)
    return {
        "sessions": [
            {
                "id": row["id"],
                "title": row["title"],
                "subjectId": row["subject_id"],
                "topicId": row["topic_id"],
                "createdAt": row["created_at"],
                "updatedAt": row["updated_at"],
                "messageCount": int(row["message_count"] or 0),
            }
            for row in rows
        ]
    }


def get_transcript(client_id: str, session_id: str) -> dict[str, Any]:
    session = _session_or_raise(client_id, session_id)
    messages = study_model.list_messages(session_id)
    return {
        "session": study_model.session_payload(session, len(messages)),
        "messages": [study_model.message_payload(row) for row in messages],
    }


def delete_session(client_id: str, session_id: str) -> None:
    if not study_model.delete_chat_session(client_id, session_id):
        raise NotFound("That conversation is not available for this study client.")


def _flatten_sections(sections: list[dict[str, Any]]) -> str:
    """Keep assistant context after a page refresh without storing raw HTML."""
    parts: list[str] = []
    for section in sections:
        heading = section.get("heading")
        if heading:
            parts.append(str(heading))
        for block in section.get("blocks") or []:
            kind = block.get("kind")
            if kind in {"text", "lead", "heading"}:
                parts.append(str(block.get("text") or ""))
            elif kind == "callout":
                parts.append(str(block.get("text") or ""))
            elif kind == "list":
                parts.extend(str(item) for item in block.get("items") or [])
            elif kind == "steps":
                parts.extend(
                    f"{item.get('title') or ''}: {item.get('text') or ''}".strip(": ")
                    for item in block.get("items") or []
                )
            elif kind == "table":
                parts.append(" | ".join(block.get("head") or []))
                parts.extend(" | ".join(row) for row in block.get("rows") or [])
            elif kind in {"equation", "code"}:
                parts.extend(str(line) for line in block.get("lines") or [])
            elif kind == "diagram":
                parts.append(
                    f"{block.get('title') or 'Diagram'}: " + " -> ".join(block.get("nodes") or [])
                )
            elif kind == "keywords":
                parts.extend(
                    f"{item.get('term')}: {item.get('meaning')}"
                    for item in block.get("items") or []
                )
            elif kind == "questionSet":
                for group in block.get("groups") or []:
                    parts.append(str(group.get("marks") or ""))
                    parts.extend(
                        str(item.get("question") or "")
                        for item in group.get("items") or []
                    )
    return "\n".join(part for part in parts if part).strip()[:4000]


def _history_messages(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = []
    for row in rows[-CHAT_HISTORY_LIMIT:]:
        content = row["text"].strip()
        if not content:
            continue
        messages.append(
            {
                "role": "assistant" if row["role"] == "assistant" else "user",
                "content": content[:2500],
            }
        )
    return messages


def post_message(
    client_id: str,
    session_id: str,
    message: str,
    *,
    regenerate: bool = False,
) -> dict[str, Any]:
    session = _session_or_raise(client_id, session_id)
    ctx = load_topic_context(session["subject_id"], session["topic_id"])
    text = (message or "").strip()
    if len(text) > CHAT_MESSAGE_MAX_CHARS:
        raise ValidationError(f"Keep each message under {CHAT_MESSAGE_MAX_CHARS} characters.")
    if not text and not regenerate:
        raise ValidationError("Write a question before sending it.")

    if regenerate and not text:
        study_model.delete_last_assistant_message(session_id)
    elif text:
        study_model.add_message(
            session_id,
            "user",
            [{"heading": "You", "blocks": [{"kind": "text", "text": text}]}],
            text,
        )

    rows = study_model.list_messages(session_id)
    if not rows:
        raise ValidationError("Write a question before sending it.")

    task = (
        "TASK: Answer the student's latest message as a follow-up on this topic. "
        "Keep the same subject and topic; never drift into another subject. "
        "If the student asks to simplify, give another example, explain the diagram, make the answer "
        "suitable for 16 marks, compare two concepts or solve a problem, do exactly that. "
        "Use these sections when they help: Direct answer, Explanation, Example, Key points. "
        "Return JSON shaped like "
        '{"title": "short title", "sections": [{"heading": "", "blocks": []}], "warnings": []}.'
    )
    conversation = [
        {"role": "system", "content": ai_service.TUTOR_SYSTEM},
        {
            "role": "user",
            "content": (
                f"Study context for this conversation:\n{ctx.prompt_block()}\n\n"
                + ai_service.BLOCK_JSON_SPEC
            ),
        },
        *_history_messages(rows),
        {"role": "user", "content": task},
    ]
    raw = ai_service.complete_json(conversation, max_tokens=AI_TOKENS_CHAT)
    sections = ai_service.normalize_sections(raw.get("sections"))
    if not sections:
        raise AiMalformedResponse("The AI did not return a readable reply. Try sending again.")

    plain = _flatten_sections(sections) or "See the reply above."
    study_model.add_message(session_id, "assistant", sections, plain)
    study_model.touch_chat_session(session_id)

    rows = study_model.list_messages(session_id)
    refreshed = study_model.chat_session(client_id, session_id)
    assert refreshed is not None
    return {
        "session": study_model.session_payload(refreshed, len(rows)),
        "messages": [study_model.message_payload(row) for row in rows],
    }
