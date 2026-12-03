"""Admin-only endpoints."""

from __future__ import annotations

from flask import Blueprint, g, jsonify, request

from auth import admin_required
from errors import ValidationError
from models import user as user_model
from services import auth_service

bp = Blueprint("admin", __name__, url_prefix="/api/admin")


@bp.get("/students")
@admin_required
def list_students():
    query = (request.args.get("query") or request.args.get("q") or "").strip()
    department = (request.args.get("department") or "").strip()
    semester = (request.args.get("semester") or "").strip()
    status = (request.args.get("status") or "").strip()
    rows = user_model.list_students(
        query=query, department=department, semester=semester, status=status
    )
    return jsonify(
        {
            "students": user_model.student_list_payload(rows),
            "total": user_model.count_students(),
        }
    )


@bp.post("/students/<user_id>/block")
@admin_required
def block_student(user_id: str):
    data = request.get_json(silent=True) or {}
    reason = str(data.get("reason") or "").strip()
    note = str(data.get("note") or data.get("explanation") or "").strip()
    disclose = bool(data.get("discloseReason") or data.get("disclose_reason") or False)
    if reason not in auth_service.BLOCKED_ACCOUNT_REASONS:
        raise ValidationError("Choose a valid blocking reason.")
    target = user_model.get_user(user_id)
    if not target or target.get("role") != "student":
        raise ValidationError("Only student accounts can be blocked.")
    if user_id == g.current_user["id"]:
        raise ValidationError("You cannot block your own account.")
    user_model.block_user(
        user_id,
        admin_id=g.current_user["id"],
        reason=reason,
        note=note,
        disclose=disclose,
    )
    return jsonify({"ok": True})


@bp.post("/students/<user_id>/unblock")
@admin_required
def unblock_student(user_id: str):
    target = user_model.get_user(user_id)
    if not target or target.get("role") != "student":
        raise ValidationError("Only student accounts can be unblocked.")
    if user_id == g.current_user["id"]:
        raise ValidationError("You cannot unblock your own account.")
    user_model.unblock_user(user_id, admin_id=g.current_user["id"])
    return jsonify({"ok": True})


@bp.get("/students/<user_id>/account-history")
@admin_required
def account_history(user_id: str):
    target = user_model.get_user(user_id)
    if not target or target.get("role") != "student":
        raise ValidationError("Student account not found.")
    events = user_model.list_account_status_events(user_id)
    return jsonify({"events": events})