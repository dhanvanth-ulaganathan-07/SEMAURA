"""Chat endpoints: conversations scoped to a topic and its history."""

from __future__ import annotations

from flask import Blueprint, g, jsonify, request

from routes.common import client_id_required
from services import chat_service

bp = Blueprint("chat", __name__, url_prefix="/api")


def _body() -> dict:
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _field(body: dict, key: str, label: str) -> str:
    from errors import ValidationError

    value = str(body.get(key) or "").strip()
    if not value:
        raise ValidationError(f"Choose {label} first.")
    return value


@bp.post("/chat/sessions")
def create_chat_session():
    client_id = g.current_user["id"]
    body = _body()
    from models import subject as subject_model
    if not subject_model.get_subject_for_user(str(body.get("subjectId") or "").strip(), g.current_user["id"]):
        from errors import NotFound
        raise NotFound("That subject no longer exists.")
    session = chat_service.create_session(
        client_id,
        _field(body, "subjectId", "a subject"),
        _field(body, "topicId", "a topic"),
        title=str(body.get("title") or "").strip() or None,
    )
    return jsonify(session), 201


@bp.get("/chat/sessions")
def list_chat_sessions():
    client_id = g.current_user["id"]
    subject_id = (request.args.get("subjectId") or "").strip()
    from models import subject as subject_model
    if subject_id and not subject_model.get_subject_for_user(subject_id, g.current_user["id"]):
        from errors import NotFound
        raise NotFound("That subject no longer exists.")
    topic_id = (request.args.get("topicId") or "").strip() or None
    from errors import ValidationError

    if not subject_id:
        raise ValidationError("Choose a subject to list its conversations.")
    return jsonify(chat_service.list_sessions(client_id, subject_id, topic_id))


@bp.get("/chat/sessions/<session_id>")
def get_chat_session(session_id: str):
    client_id = g.current_user["id"]
    return jsonify(chat_service.get_transcript(client_id, session_id))


@bp.post("/chat/sessions/<session_id>/messages")
def post_chat_message(session_id: str):
    client_id = g.current_user["id"]
    body = _body()
    transcript = chat_service.post_message(
        client_id,
        session_id,
        str(body.get("message") or ""),
        regenerate=bool(body.get("regenerate")),
    )
    return jsonify(transcript)


@bp.delete("/chat/sessions/<session_id>")
def delete_chat_session(session_id: str):
    client_id = g.current_user["id"]
    chat_service.delete_session(client_id, session_id)
    return jsonify({"ok": True, "sessionId": session_id})
