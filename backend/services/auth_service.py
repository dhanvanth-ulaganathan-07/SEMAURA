"""Authentication, sessions, registration and profile management."""

from __future__ import annotations

import os
import time
from collections import defaultdict
from typing import Any

from werkzeug.security import check_password_hash, generate_password_hash

from database.db import execute, query_one, transaction
from errors import ConfigurationError, NotFound, ServiceError, ValidationError
from models import user as user_model
from models.subject import now_iso

BLOCKED_ACCOUNT_REASONS = (
    "Suspected illegal activity",
    "Misuse of the platform",
    "Abusive behaviour",
    "Violation of platform policies",
    "Other",
)


def account_blocked_message(user: dict[str, Any]) -> str:
    reason = str(user.get("block_reason") or "").strip()
    disclosed = bool(user.get("block_disclose"))
    if reason and reason != "Suspected illegal activity" and disclosed:
        return (
            "Your account has been blocked by the administrator. "
            f"Reason: {reason}. You cannot access SEMAURA at this time. "
            "Please contact the administrator for further clarification."
        )
    return (
        "Your account has been blocked by the administrator due to suspected "
        "illegal activity or a violation of platform policies. You cannot access "
        "SEMAURA at this time. Please contact the administrator for further "
        "clarification."
    )


# In-memory throttling (per process). Good enough for the local single-node app.
_ATTEMPTS: dict[str, list[float]] = defaultdict(list)
_MAX_ATTEMPTS = 5
_WINDOW_SECONDS = 300
_LOCKOUT_SECONDS = 300


def _throttle_key(identifier: str, ip: str) -> str:
    return f"{ip}:{identifier.lower()}"


def _prune(key: str, now: float) -> None:
    _ATTEMPTS[key] = [t for t in _ATTEMPTS[key] if now - t < _WINDOW_SECONDS]


def check_rate_limit(identifier: str, ip: str) -> None:
    key = _throttle_key(identifier, ip)
    now = time.time()
    _prune(key, now)
    if len(_ATTEMPTS[key]) >= _MAX_ATTEMPTS:
        raise ServiceError(
            "Too many failed login attempts. Try again in a few minutes.",
            code="rate_limited",
            status=429,
            retryable=True,
        )


def record_failure(identifier: str, ip: str) -> None:
    key = _throttle_key(identifier, ip)
    _ATTEMPTS[key].append(time.time())


def clear_failures(identifier: str, ip: str) -> None:
    _ATTEMPTS.pop(_throttle_key(identifier, ip), None)


def validate_password(password: str) -> None:
    if not password or len(password) < 8:
        raise ValidationError("Password must be at least 8 characters long.")
    if not any(c.islower() for c in password) or not any(c.isupper() for c in password):
        raise ValidationError("Password must include both uppercase and lowercase letters.")
    if not any(c.isdigit() for c in password):
        raise ValidationError("Password must include at least one number.")


def validate_hint(hint: str, password: str) -> str:
    value = (hint or "").strip()[:200]
    if not value:
        raise ValidationError("Password hint is required.")
    if password and password.lower() in value.lower():
        raise ValidationError("The hint must not contain the password.")
    lowered = value.lower()
    for token in ("password", "passwd", "secret"):
        if token in lowered and len(value) < 40:
            pass
    return value


def register_student(data: dict[str, Any]) -> dict[str, Any]:
    name = str(data.get("name") or "").strip()
    semester = str(data.get("semester") or "").strip()
    college = str(data.get("college") or "").strip()
    department = str(data.get("department") or "").strip()
    email = str(data.get("email") or "").strip()
    password = str(data.get("password") or "")
    confirm = str(data.get("confirmPassword") or data.get("confirm_password") or "")
    hint = str(data.get("passwordHint") or data.get("password_hint") or "")

    if not name:
        raise ValidationError("Full name is required.")
    if not user_model.valid_semester(semester):
        raise ValidationError("Select a valid semester.")
    if not college:
        raise ValidationError("College name is required.")
    if not department:
        raise ValidationError("Department is required.")
    if not user_model.valid_email(email):
        raise ValidationError("Enter a valid email address.")
    validate_password(password)
    if password != confirm:
        raise ValidationError("The password confirmation does not match.")
    hint = validate_hint(hint, password)

    existing = user_model.get_user_by_email(email)
    if existing:
        raise ValidationError("An account with this email already exists.", code="duplicate_email")

    password_hash = generate_password_hash(password, method="pbkdf2:sha256", salt_length=16)
    user = user_model.create_user(
        name=name,
        email=email,
        password_hash=password_hash,
        role="student",
        semester=semester,
        college=college,
        department=department,
        password_hint=hint,
        must_change_password=False,
    )
    return user_model.user_payload(user)


def login(identifier: str, password: str, ip: str) -> dict[str, Any]:
    ident = (identifier or "").strip()
    if not ident or not password:
        raise ValidationError("Enter your login identifier and password.")
    check_rate_limit(ident, ip)
    user = None
    # Admin identifier "admin@123" is not an email.
    if ident.lower() == os.environ.get("SEMAURA_ADMIN_IDENTIFIER", "admin@123").lower():
        user = user_model.get_user_by_identifier(ident)
    else:
        user = user_model.get_user_by_email(ident)
    if not user:
        record_failure(ident, ip)
        raise ValidationError("Invalid credentials.")
    if (user.get("account_status") or "active") != "active":
        raise ServiceError(
            account_blocked_message(user),
            code="account_blocked",
            status=403,
        )
    if not check_password_hash(user["password_hash"], password):
        record_failure(ident, ip)
        # Return hint without revealing password.
        hint = user.get("password_hint") or ""
        raise ServiceError(
            "Incorrect password.",
            code="invalid_password",
            status=401,
            details={"passwordHint": hint},
        )
    clear_failures(ident, ip)
    return user_model.user_payload(user)


def change_password(user_id: str, current: str, new_password: str, confirm: str) -> None:
    user = user_model.get_user(user_id)
    if not user:
        raise NotFound("User not found.")
    if not check_password_hash(user["password_hash"], current):
        raise ValidationError("Current password is incorrect.")
    validate_password(new_password)
    if new_password != confirm:
        raise ValidationError("The password confirmation does not match.")
    hint = user.get("password_hint") or ""
    if hint and new_password.lower() in hint.lower():
        pass
    password_hash = generate_password_hash(new_password, method="pbkdf2:sha256", salt_length=16)
    user_model.set_password_hash(user_id, password_hash, must_change=False)


def update_profile(user_id: str, data: dict[str, Any]) -> dict[str, Any]:
    user = user_model.get_user(user_id)
    if not user:
        raise NotFound("User not found.")
    payload = user_model.update_profile(
        user_id,
        name=data.get("name", user["name"]),
        semester=data.get("semester", user["semester"]),
        college=data.get("college", user["college"]),
        department=data.get("department", user["department"]),
    )
    return user_model.user_payload(payload)


def bootstrap() -> None:
    """Create initial accounts from environment variables if missing.

    Passwords are read only from the environment. An account that already
    exists is never modified, so restarts preserve existing credentials.
    """
    admin_ident = os.environ.get("SEMAURA_ADMIN_IDENTIFIER", "admin@123")
    admin_password = os.environ.get("SEMAURA_ADMIN_PASSWORD")
    admin_name = os.environ.get("SEMAURA_ADMIN_NAME", "Administrator")

    student_email = os.environ.get("SEMAURA_STUDENT_EMAIL", "dhanvanthulags@gmail.com")
    student_password = os.environ.get("SEMAURA_STUDENT_PASSWORD")
    student_name = os.environ.get("SEMAURA_STUDENT_NAME", "Dhanvanth")

    # Admin
    admin = user_model.get_user_by_identifier(admin_ident)
    if admin is None and "@" in admin_ident:
        admin = user_model.get_user_by_email(admin_ident.lower())
    if admin is None:
        # store admin with a synthetic email if needed
        email = admin_ident if "@" in admin_ident else f"{admin_ident}@semaura.local"
        # avoid collision
        existing = user_model.get_user_by_email(email)
        if existing:
            admin = existing
        else:
            if not (admin_password and str(admin_password).strip()):
                raise ConfigurationError(
                    "SEMAURA_ADMIN_PASSWORD must be set to create the initial "
                    "administrator account. Configure it in the environment or "
                    "backend/.env and restart."
                )
            password_hash = generate_password_hash(
                admin_password, method="pbkdf2:sha256", salt_length=16
            )
            admin = user_model.create_user(
                name=admin_name,
                email=email,
                password_hash=password_hash,
                role="admin",
                must_change_password=True,
            )
    # Student
    student = user_model.get_user_by_email(student_email)
    if student is None:
        if not (student_password and str(student_password).strip()):
            raise ConfigurationError(
                "SEMAURA_STUDENT_PASSWORD must be set to create the initial "
                "student account. Configure it in the environment or "
                "backend/.env and restart."
            )
        password_hash = generate_password_hash(
            student_password, method="pbkdf2:sha256", salt_length=16
        )
        student = user_model.create_user(
            name=student_name,
            email=student_email,
            password_hash=password_hash,
            role="student",
            must_change_password=True,
        )

    # Migration: assign ownerless subjects to initial student.
    try:
        from database.db import execute as db_execute, query_all as db_query_all
        rows = db_query_all("SELECT id FROM subjects WHERE user_id IS NULL")
        for row in rows:
            db_execute("UPDATE subjects SET user_id = ? WHERE id = ?", (student["id"], row["id"]))
    except Exception:
        pass


def migrate_add_user_id() -> None:
    pass
