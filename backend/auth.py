"""Authentication helpers and decorators for Flask routes."""

from __future__ import annotations

from functools import wraps
from typing import Any

from flask import g, jsonify, request, session

from errors import ServiceError
from models import user as user_model


def current_user() -> dict[str, Any] | None:
    user_id = session.get("user_id")
    if not user_id:
        return None
    user = user_model.get_user(user_id)
    if not user:
        session.pop("user_id", None)
        session.pop("pv", None)
        return None
    if session.get("pv") != user.get("password_version", 0):
        session.clear()
        return None
    if (user.get("account_status") or "active") != "active":
        session["account_blocked_notice"] = True
        session["account_blocked_reason"] = str(user.get("block_reason") or "")
        session["account_blocked_disclose"] = bool(user.get("block_disclose"))
        session.pop("user_id", None)
        session.pop("pv", None)
        return None
    return user


def current_user_id() -> str | None:
    user = current_user()
    return user["id"] if user else None


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user:
            if session.get("account_blocked_notice"):
                session.pop("account_blocked_notice", None)
                reason = str(session.pop("account_blocked_reason", "") or "")
                disclosed = bool(session.pop("account_blocked_disclose", False))
                from services.auth_service import account_blocked_message
                message = account_blocked_message(
                    {"block_reason": reason, "block_disclose": 1 if disclosed else 0}
                )
                raise ServiceError(message, code="account_blocked", status=403)
            raise ServiceError("Authentication required.", code="unauthenticated", status=401)
        g.current_user = user
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user:
            raise ServiceError("Authentication required.", code="unauthenticated", status=401)
        if user["role"] != "admin":
            raise ServiceError("Administrator access required.", code="forbidden", status=403)
        g.current_user = user
        return view(*args, **kwargs)
    return wrapped


def subject_owner(subject_id: str, user_id: str) -> bool:
    from database.db import query_one
    row = query_one("SELECT user_id FROM subjects WHERE id = ?", (subject_id,))
    if not row:
        return False
    return row["user_id"] == user_id or row["user_id"] is None
