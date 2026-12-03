"""Phase 4.4 progress intelligence endpoints.

Every write validates the subject and the topic ownership before anything is
stored. The same service powers the Progress page and the Exam Rescue planner,
so both always read one progress calculation.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, g, jsonify, request

from auth import login_required
from errors import NotFound, ValidationError
from models import subject as subject_model
from services import progress_service


def _ensure_subject(subject_id: str, user_id: str) -> None:
    subject = subject_model.get_subject_for_user(subject_id, user_id)
    if not subject:
        raise NotFound("That subject no longer exists. Refresh the subject library.")

bp = Blueprint("progress", __name__, url_prefix="/api/progress")


def _body() -> dict[str, Any]:
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _subject_id(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValidationError("Choose a subject first.")
    return text


@login_required
@bp.get("")
def progress_overview():
    return jsonify(progress_service.overview(g.current_user["id"]))


@login_required
@bp.get("/weak-topics")
def weak_topics():
    subject_id = _subject_id(request.args.get("subjectId"))
    _ensure_subject(subject_id, g.current_user["id"])
    return jsonify(progress_service.weak_topics(subject_id))


@login_required
@bp.get("/subjects/<subject_id>")
def subject_progress(subject_id: str):
    _ensure_subject(subject_id, g.current_user["id"])
    return jsonify(progress_service.subject_payload(subject_id))


@login_required
@bp.get("/topics/<topic_id>")
def topic_progress(topic_id: str):
    subject_id = _subject_id(request.args.get("subjectId"))
    _ensure_subject(subject_id, g.current_user["id"])
    return jsonify(progress_service.topic_payload(subject_id, topic_id))


@login_required
@bp.patch("/topics/<topic_id>")
def update_topic_progress(topic_id: str):
    body = _body()
    subject_id = _subject_id(body.get("subjectId"))
    _ensure_subject(subject_id, g.current_user["id"])
    return jsonify(
        progress_service.set_topic_status(subject_id, topic_id, body.get("status"))
    )


@login_required
@bp.post("/reset")
def reset_learning_progress():
    body = _body()
    if body.get("confirm") is not True:
        raise ValidationError(
            "Confirm the progress reset before it can run."
        )
    return jsonify(progress_service.reset_progress(g.current_user["id"]))


@login_required
@bp.post("/topics/<topic_id>/activities")
def log_study_activity(topic_id: str):
    body = _body()
    subject_id = _subject_id(body.get("subjectId"))
    _ensure_subject(subject_id, g.current_user["id"])
    payload = progress_service.log_activity(
        subject_id,
        topic_id,
        kind=body.get("kind"),
        minutes=body.get("minutes"),
        note=body.get("note"),
        duplicate_key=body.get("duplicateKey"),
    )
    return jsonify(payload), 200 if payload["duplicate"] else 201
