"""Shared client for the SEMAURA AI tutor.

Every model call is JSON-only. Credentials live only here, on the server. When
no key is configured the tutor returns a clear error instead of a fake answer.
"""

from __future__ import annotations

import json
import re
import socket
import time
import urllib.error
import urllib.request
from typing import Any

from config import (
    AI_TEMPERATURE,
    AI_TIMEOUT_SECONDS,
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_MODEL,
)
from errors import (
    AiMalformedResponse,
    AiNotConfigured,
    AiRateLimited,
    AiTimeout,
    AiUnavailable,
)

TUTOR_SYSTEM = (
    "You are SEMAURA, an academic study companion for university students. "
    "Use the supplied syllabus context for subject, unit and topic names. "
    "Everything else you write is your own general educational explanation; you are not a professor "
    "and you have not seen lecture notes. Never claim that your answer is official, recommended by the "
    "university, or taken from previous question papers. "
    "Return exactly one JSON object and nothing else: no Markdown, no code fences, no HTML. "
    "All strings are plain text; line breaks inside a code block are separate lines, not \\n escapes. "
    "Write clear, technically correct English. Prefer short paragraphs to long walls of text. "
    "If the syllabus context is thin, say so in \"warnings\" rather than inventing syllabus details."
)

MAX_STRINGS = 6000
MAX_BLOCKS_PER_SECTION = 40
MAX_SECTIONS = 24
MAX_WARNINGS = 12

BLOCK_JSON_SPEC = """Every section needs "heading" and a non-empty "blocks" array. Each block is one of:
{\"kind\":\"text\",\"text\":\"...\"}
{\"kind\":\"list\",\"items\":[\"...\"],\"ordered\":false}
{\"kind\":\"steps\",\"items\":[{\"title\":\"Step name\",\"text\":\"What to do\"}]}
{\"kind\":\"table\",\"head\":[\"Column\"],\"rows\":[[\"Cell\"]],\"caption\":\"...\"}
{\"kind\":\"equation\",\"lines\":[\"f(n) = O(log n)\"],\"note\":\"...\"}
{\"kind\":\"code\",\"language\":\"python\",\"lines\":[\"print(1)\"],\"caption\":\"...\"}
{\"kind\":\"diagram\",\"title\":\"...\",\"nodes\":[\"Step one\",\"Step two\"],\"caption\":\"...\"}
{\"kind\":\"callout\",\"label\":\"...\",\"text\":\"...\"}
{\"kind\":\"keywords\",\"items\":[{\"term\":\"...\",\"meaning\":\"...\"}]}
Use plain text inside every string. Never use HTML or Markdown syntax."""

ALLOWED_BLOCK_KINDS = {
    "lead",
    "heading",
    "text",
    "list",
    "steps",
    "table",
    "equation",
    "code",
    "diagram",
    "callout",
    "keywords",
    "questions",
    "drill",
    "questionSet",
}


def configured() -> bool:
    return bool(LLM_API_KEY)


def require_configured() -> None:
    if not configured():
        raise AiNotConfigured(
            "SEMAURA's AI tutor is not configured. Set LLM_API_KEY (and LLM_BASE_URL, LLM_MODEL) "
            "in backend/.env, restart the backend, and try again."
        )


def _text(value: Any, limit: int = MAX_STRINGS) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = re.sub(r"\s+", " ", value).strip()
    return cleaned[:limit]


def _string_list(value: Any, limit: int, length: int = 900) -> list[str]:
    if not isinstance(value, list):
        return []
    items: list[str] = []
    for raw in value[:limit]:
        text = _text(raw, length)
        if text:
            items.append(text)
    return items


def _post_chat(payload: dict[str, Any], use_format: bool = True) -> str:
    body = dict(payload)
    if use_format:
        body["response_format"] = {"type": "json_object"}

    request = urllib.request.Request(
        f"{LLM_BASE_URL}/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {LLM_API_KEY}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=AI_TIMEOUT_SECONDS) as response:
            data = json.loads(response.read().decode("utf-8", "replace"))
    except socket.timeout as exc:
        raise AiTimeout(f"The AI provider did not answer within {AI_TIMEOUT_SECONDS} seconds.") from exc
    except TimeoutError as exc:
        raise AiTimeout(f"The AI provider did not answer within {AI_TIMEOUT_SECONDS} seconds.") from exc
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")
        except Exception:
            detail = ""
        if exc.code == 400 and use_format and "response_format" in detail:
            return _post_chat(payload, use_format=False)
        if exc.code == 429:
            raise AiRateLimited(
                "The AI provider is rate limiting requests. Wait a moment and try again."
            ) from exc
        if exc.code in {401, 403}:
            raise AiUnavailable(
                "The AI provider rejected the API key in backend/.env. Check LLM_API_KEY and restart."
            ) from exc
        print(f"AI provider HTTP {exc.code}: {detail[:1000]}", flush=True)
        raise AiUnavailable(f"The AI provider answered with HTTP {exc.code}.") from exc
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", None)
        if isinstance(reason, (TimeoutError, socket.timeout)):
            raise AiTimeout(f"The AI provider did not answer within {AI_TIMEOUT_SECONDS} seconds.") from exc
        raise AiUnavailable("The AI provider could not be reached from this machine.") from exc
    except (ValueError, OSError) as exc:
        raise AiUnavailable("The AI provider response could not be read.") from exc

    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise AiMalformedResponse("The AI response did not contain a message.") from exc

    if isinstance(content, list):
        content = "".join(
            str(part.get("text", "")) if isinstance(part, dict) else str(part) for part in content
        )
    if not isinstance(content, str) or not content.strip():
        raise AiMalformedResponse("The AI returned an empty answer. Try again.")
    return content


def parse_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?", "", cleaned, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"```$", "", cleaned).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end <= start:
        raise AiMalformedResponse(
            "The AI response was not the JSON SEMAURA expects. Try generating again."
        )
    try:
        parsed = json.loads(cleaned[start : end + 1])
    except ValueError as exc:
        raise AiMalformedResponse(
            "The AI response could not be read as JSON. Try generating again."
        ) from exc
    if not isinstance(parsed, dict):
        raise AiMalformedResponse("The AI response did not contain a study object.")
    return parsed


def complete_json(messages: list[dict[str, str]], *, max_tokens: int, temperature: float | None = None) -> dict[str, Any]:
    """Call the configured provider and return validated JSON.

    A rate limit or a transient upstream error is retried once before it is
    surfaced, so a momentary 429 does not waste the student's request.
    """
    require_configured()
    payload = {
        "model": LLM_MODEL,
        "messages": messages,
        "temperature": AI_TEMPERATURE if temperature is None else temperature,
        "max_tokens": max_tokens,
    }
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            return parse_json(_post_chat(payload))
        except (AiRateLimited, AiUnavailable) as exc:
            last_error = exc
            if attempt == 0:
                time.sleep(0.9)
                continue
            raise
    assert last_error is not None
    raise last_error


# --------------------------------------------------------------------------- #
# Block normalisation — never render untrusted model output as HTML.
# --------------------------------------------------------------------------- #


def _normalize_block(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, str):
        text = _text(raw)
        return {"kind": "text", "text": text} if text else None
    if not isinstance(raw, dict):
        return None

    kind = _text(raw.get("kind"), 30)
    if kind not in ALLOWED_BLOCK_KINDS:
        return None

    if kind in {"lead", "text"}:
        text = _text(raw.get("text"))
        return {"kind": kind, "text": text} if text else None

    if kind == "heading":
        text = _text(raw.get("text"), 180)
        if not text:
            return None
        meta = _text(raw.get("meta"), 120)
        return {"kind": "heading", "text": text, **({"meta": meta} if meta else {})}

    if kind == "list":
        items = _string_list(raw.get("items"), 20)
        if not items:
            return None
        return {"kind": "list", "items": items, "ordered": bool(raw.get("ordered"))}

    if kind == "steps":
        items: list[dict[str, str]] = []
        for entry in (raw.get("items") or [])[:14]:
            if isinstance(entry, str):
                text = _text(entry)
                if text:
                    items.append({"title": "", "text": text})
            elif isinstance(entry, dict):
                title = _text(entry.get("title"), 160)
                text = _text(entry.get("text"))
                if title or text:
                    items.append({"title": title, "text": text})
        return {"kind": "steps", "items": items} if items else None

    if kind == "table":
        head = _string_list(raw.get("head"), 8, 180)
        if not head:
            return None
        rows: list[list[str]] = []
        for row in (raw.get("rows") or [])[:16]:
            if not isinstance(row, list):
                continue
            cells = [_text(cell, 900) for cell in row[: len(head)]]
            if len(cells) < len(head):
                cells += [""] * (len(head) - len(cells))
            if any(cells):
                rows.append(cells)
        if not rows:
            return None
        caption = _text(raw.get("caption"), 240)
        return {"kind": "table", "head": head, "rows": rows, **({"caption": caption} if caption else {})}

    if kind == "equation":
        lines = _string_list(raw.get("lines"), 8, 300)
        if not lines:
            return None
        note = _text(raw.get("note"), 300)
        return {"kind": "equation", "lines": lines, **({"note": note} if note else {})}

    if kind == "code":
        language = _text(raw.get("language"), 30) or "text"
        lines = _string_list(raw.get("lines"), 48, 300)
        if not lines:
            return None
        caption = _text(raw.get("caption"), 240)
        return {"kind": "code", "language": language, "lines": lines, **({"caption": caption} if caption else {})}

    if kind == "diagram":
        title = _text(raw.get("title"), 120) or "Diagram"
        nodes = _string_list(raw.get("nodes"), 12, 240)
        if not nodes:
            return None
        caption = _text(raw.get("caption"), 240)
        return {"kind": "diagram", "title": title, "nodes": nodes, **({"caption": caption} if caption else {})}

    if kind == "callout":
        label = _text(raw.get("label"), 80) or "Note"
        text = _text(raw.get("text"))
        return {"kind": "callout", "label": label, "text": text} if text else None

    if kind == "keywords":
        items: list[dict[str, str]] = []
        for entry in (raw.get("items") or [])[:16]:
            if not isinstance(entry, dict):
                continue
            term = _text(entry.get("term"), 120)
            meaning = _text(entry.get("meaning"), 600)
            if term and meaning:
                items.append({"term": term, "meaning": meaning})
        return {"kind": "keywords", "items": items} if items else None

    if kind == "questions":
        groups: list[dict[str, Any]] = []
        for entry in (raw.get("groups") or [])[:6]:
            if not isinstance(entry, dict):
                continue
            marks = _text(entry.get("marks"), 40) or "Questions"
            items = _string_list(entry.get("items"), 10, 600)
            if items:
                groups.append({"marks": marks, "items": items})
        return {"kind": "questions", "groups": groups} if groups else None

    if kind == "drill":
        questions: list[dict[str, str]] = []
        for entry in (raw.get("questions") or [])[:12]:
            if not isinstance(entry, dict):
                continue
            prompt = _text(entry.get("prompt"), 600)
            answer = _text(entry.get("answer"))
            if prompt and answer:
                questions.append({"prompt": prompt, "answer": answer})
        return {"kind": "drill", "questions": questions} if questions else None

    if kind == "questionSet":
        groups = []
        for entry in (raw.get("groups") or [])[:5]:
            if not isinstance(entry, dict):
                continue
            marks = _text(entry.get("marks"), 40) or "Practice"
            items = []
            for item in (entry.get("items") or [])[:10]:
                if not isinstance(item, dict):
                    continue
                question = _text(item.get("question"), 600)
                why = _text(item.get("why"), 600)
                if question:
                    items.append({"question": question, "why": why})
            if items:
                groups.append({"marks": marks, "items": items})
        return {"kind": "questionSet", "groups": groups} if groups else None

    return None


def normalize_blocks(raw_blocks: Any) -> list[dict[str, Any]]:
    if isinstance(raw_blocks, str):
        paragraphs = [part.strip() for part in raw_blocks.split("\n\n") if part.strip()]
        return [{"kind": "text", "text": _text(part)} for part in paragraphs[:MAX_BLOCKS_PER_SECTION]]
    if not isinstance(raw_blocks, list):
        return []
    blocks: list[dict[str, Any]] = []
    for raw in raw_blocks[:MAX_BLOCKS_PER_SECTION]:
        block = _normalize_block(raw)
        if block:
            blocks.append(block)
    return blocks


def normalize_sections(raw_sections: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_sections, list):
        return []
    sections: list[dict[str, Any]] = []
    used_headings: set[str] = set()
    for raw in raw_sections[:MAX_SECTIONS]:
        if not isinstance(raw, dict):
            continue
        heading = _text(raw.get("heading"), 180)
        if not heading:
            continue
        if heading.lower() in used_headings:
            continue
        blocks = normalize_blocks(raw.get("blocks") if "blocks" in raw else raw.get("content"))
        if not blocks:
            continue
        used_headings.add(heading.lower())
        sections.append({"heading": heading, "blocks": blocks})
    return sections


def collect_warnings(raw: Any, extra: list[str] | None = None) -> list[str]:
    warnings = _string_list(raw, MAX_WARNINGS, 600)
    for message in extra or []:
        text = _text(message, 600)
        if text and text not in warnings:
            warnings.append(text)
    return warnings[:MAX_WARNINGS]
