"""Phase 4.4 exam rescue endpoints: plans, replanning and session progress."""

from __future__ import annotations

from typing import Any

from flask import Blueprint, g, jsonify, request

from auth import login_required
from errors import NotFound, ValidationError
from models import subject as subject_model
from services import exam_rescue_service


def _ensure_subject(subject_id: str, user_id: str) -> None:
    if not subject_model.get_subject_for_user(subject_id, user_id):
        raise NotFound("That subject no longer exists. Refresh the subject library.")

bp = Blueprint("exam", __name__, url_prefix="/api")


def _body() -> dict[str, Any]:
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _subject_id(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValidationError("Choose the subject this plan prepares for.")
    return text


@login_required
@bp.get("/exam-plans")
def list_exam_plans():
    subject_id = (request.args.get("subjectId") or "").strip()
    if subject_id:
        _ensure_subject(subject_id, g.current_user["id"])
    return jsonify(exam_rescue_service.list_plans(subject_id, g.current_user["id"]))


@login_required
@bp.post("/exam-plans")
def create_exam_plan():
    body = _body()
    subject_id = _subject_id(body.get("subjectId"))
    _ensure_subject(subject_id, g.current_user["id"])
    return (
        jsonify(
            exam_rescue_service.create_plan(
                subject_id,
                exam_date=body.get("examDate"),
                daily_minutes=body.get("dailyMinutes"),
                intensity=body.get("intensity"),
            )
        ),
        201,
    )


@login_required
@bp.get("/exam-plans/<plan_id>")
def get_exam_plan(plan_id: str):
    plan = exam_rescue_service.get_plan(plan_id, g.current_user["id"])
    return jsonify(plan)


@login_required
@bp.patch("/exam-plans/<plan_id>")
def update_exam_plan(plan_id: str):
    body = _body()
    if not body:
        raise ValidationError(
            "Send a new date, daily minutes, intensity or status to update the plan."
        )
    return jsonify(exam_rescue_service.update_plan(plan_id, body, g.current_user["id"]))


@login_required
@bp.post("/exam-plans/<plan_id>/replan")
def replan_exam_plan(plan_id: str):
    body = _body()
    reason = " ".join(str(body.get("reason") or "").split())[:200]
    return jsonify(
        exam_rescue_service.replan(plan_id, reason=reason or "Replanned on request", user_id=g.current_user["id"])
    )


@login_required
@bp.patch("/exam-plans/<plan_id>/tasks/<task_id>")
def update_exam_plan_task(plan_id: str, task_id: str):
    body = _body()
    return jsonify(
        exam_rescue_service.update_task(plan_id, task_id, body.get("status"), g.current_user["id"])
    )


@login_required
@bp.delete("/exam-plans/<plan_id>")
def delete_exam_plan(plan_id: str):
    return jsonify(exam_rescue_service.delete_plan(plan_id, g.current_user["id"]))
