"""Authentication, profile and password endpoints."""

from __future__ import annotations

from flask import Blueprint, g, jsonify, request, session

from auth import login_required
from errors import NotFound, ServiceError, ValidationError
from services import auth_service
from models import user as user_model

bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def _body() -> dict:
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _client_ip() -> str:
    forwarded = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    return forwarded or (request.remote_addr or "unknown")


@bp.post("/register")
def register():
    data = _body()
    user = auth_service.register_student(data)
    session["user_id"] = user["id"]
    session["pv"] = user.get("passwordVersion", 0)
    session.permanent = True
    return jsonify({"user": user}), 201


@bp.post("/login")
def login():
    data = _body()
    identifier = data.get("identifier") or data.get("email") or ""
    password = data.get("password") or ""
    user = auth_service.login(identifier, password, _client_ip())
    session["user_id"] = user["id"]
    session["pv"] = user.get("passwordVersion", 0)
    session.permanent = True
    return jsonify({"user": user})


@bp.post("/logout")
def logout():
    session.clear()
    return jsonify({"ok": True})


@bp.get("/me")
@login_required
def me():
    return jsonify({"user": user_model.user_payload(g.current_user)})


@bp.patch("/profile")
@login_required
def profile():
    data = _body()
    user = auth_service.update_profile(g.current_user["id"], data)
    return jsonify({"user": user})


@bp.post("/change-password")
@login_required
def change_password():
    data = _body()
    auth_service.change_password(
        g.current_user["id"],
        str(data.get("currentPassword") or data.get("current_password") or ""),
        str(data.get("newPassword") or data.get("new_password") or ""),
        str(data.get("confirmPassword") or data.get("confirm_password") or ""),
    )
    updated = user_model.get_user(g.current_user["id"])
    session["pv"] = int(updated.get("password_version", 0) or 0) if updated else session.get("pv")
    return jsonify({"ok": True})