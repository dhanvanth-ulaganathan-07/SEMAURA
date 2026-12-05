"""SEMAURA syllabus intelligence backend.

Run from the backend directory:

    python -m pip install -r requirements.txt
    python app.py

The frontend dev server proxies /api to http://127.0.0.1:5000.
"""

from __future__ import annotations

import logging
import os

from flask import Flask, g, jsonify, request, session
from flask_cors import CORS
from werkzeug.exceptions import HTTPException

from config import (
    DATABASE_PATH,
    FRONTEND_ORIGINS,
    HOST,
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_MODEL,
    MATERIAL_DIR,
    MAX_MATERIAL_BYTES,
    MAX_MATERIAL_MB,
    MAX_PYQ_MB,
    MAX_UPLOAD_BYTES,
    MAX_UPLOAD_MB,
    OCR_ENABLED,
    PORT,
    PRACTICE_MAX_QUESTIONS,
    PYQ_DIR,
    PYQ_SIMILARITY_THRESHOLD,
    QB_MAX_GENERATE,
    UPLOAD_DIR,
)
from database.db import init_db
from errors import ServiceError

logger = logging.getLogger("semaura")


def create_app() -> Flask:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = max(MAX_UPLOAD_BYTES, MAX_MATERIAL_BYTES)
    app.secret_key = os.environ.get("SECRET_KEY", "semaura-dev-secret-change-me")
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "None"
    app.config["SESSION_COOKIE_SECURE"] = os.environ.get("SESSION_COOKIE_SECURE", "").lower() in {"1", "true", "yes"}
    app.config["PERMANENT_SESSION_LIFETIME"] = 60 * 60 * 24 * 7
    CORS(
        app,
        resources={r"/api/*": {"origins": FRONTEND_ORIGINS}},
        supports_credentials=True,
    )

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    MATERIAL_DIR.mkdir(parents=True, exist_ok=True)
    PYQ_DIR.mkdir(parents=True, exist_ok=True)
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    init_db()

    # Bootstrap auth accounts and migrate legacy data.
    from services import auth_service
    auth_service.bootstrap()

    from routes.auth import bp as auth_bp
    from routes.admin import bp as admin_bp
    from routes.chat import bp as chat_bp
    from routes.exam import bp as exam_bp
    from routes.materials import bp as materials_bp
    from routes.progress import bp as progress_bp
    from routes.pyq import bp as pyq_bp
    from routes.questions import bp as questions_bp
    from routes.study import bp as study_bp
    from routes.subjects import bp as subjects_bp
    from routes.syllabus import bp as syllabus_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(subjects_bp)
    app.register_blueprint(syllabus_bp)
    app.register_blueprint(study_bp)
    app.register_blueprint(chat_bp)
    app.register_blueprint(materials_bp)
    app.register_blueprint(pyq_bp)
    app.register_blueprint(questions_bp)
    app.register_blueprint(progress_bp)
    app.register_blueprint(exam_bp)

    @app.before_request
    def _require_auth_for_api():
        path = request.path or ""
        if not path.startswith("/api"):
            return None
        if request.method == "OPTIONS":
            return None
        if path == "/api/health":
            return None
        if path.startswith("/api/auth"):
            return None
        from auth import current_user as _current_user
        user = _current_user()
        if user:
            g.current_user = user
            return None
        # No authenticated user. Determine whether the session belonged to a blocked account.
        user_id = session.get("user_id")
        if user_id:
            from models import user as user_model
            record = user_model.get_user(user_id)
            if record and record.get("account_status") == "blocked":
                session.clear()
                from services import auth_service
                message = auth_service.account_blocked_message(record)
                return jsonify({"error": {"code": "account_blocked", "message": message}}), 403
        if session.get("account_blocked_notice"):
            session.pop("account_blocked_notice", None)
            reason = str(session.pop("account_blocked_reason", "") or "")
            disclosed = bool(session.pop("account_blocked_disclose", False))
            from services import auth_service
            message = auth_service.account_blocked_message(
                {"block_reason": reason, "block_disclose": 1 if disclosed else 0}
            )
            return jsonify({"error": {"code": "account_blocked", "message": message}}), 403
        return jsonify({"error": {"code": "unauthorized", "message": "Authentication required."}}), 401

    @app.get("/api/health")
    def health():
        return jsonify(
            {
                "ok": True,
                "maxUploadMb": MAX_UPLOAD_MB,
                "database": str(DATABASE_PATH),
                "uploads": str(UPLOAD_DIR),
                "ai": {"configured": bool(LLM_API_KEY), "model": LLM_MODEL, "baseUrl": LLM_BASE_URL},
                "ocr": {"enabled": OCR_ENABLED},
                "materials": {
                    "maxUploadMb": MAX_MATERIAL_MB,
                    "directory": str(MATERIAL_DIR),
                    "types": ["pdf", "docx", "txt"],
                },
                "pyq": {
                    "maxUploadMb": MAX_PYQ_MB,
                    "directory": str(PYQ_DIR),
                    "types": ["pdf"],
                    "similarityThreshold": PYQ_SIMILARITY_THRESHOLD,
                },
                "questions": {
                    "maxGenerate": QB_MAX_GENERATE,
                    "maxQuestionsPerSet": PRACTICE_MAX_QUESTIONS,
                },
            }
        )

    @app.errorhandler(ServiceError)
    def handle_service_error(error: ServiceError):
        return jsonify(error.payload()), error.status

    @app.errorhandler(HTTPException)
    def handle_http_error(error: HTTPException):
        if error.code == 413:
            payload = {
                "error": {
                    "code": "file_too_large",
                    "message": (
                        f"That upload is larger than {max(MAX_UPLOAD_MB, MAX_MATERIAL_MB)} MB. "
                        "Upload a smaller file or split the document."
                    ),
                    "retryable": False,
                    "details": {},
                }
            }
            return jsonify(payload), 413
        if error.code == 404:
            payload = {
                "error": {
                    "code": "not_found",
                    "message": "That endpoint does not exist.",
                    "retryable": False,
                    "details": {},
                }
            }
            return jsonify(payload), 404
        payload = {
            "error": {
                "code": "http_error",
                "message": error.description or "The request could not be completed.",
                "retryable": error.code >= 500,
                "details": {},
            }
        }
        return jsonify(payload), error.code or 500

    @app.errorhandler(Exception)
    def handle_unexpected_error(error: Exception):
        logger.exception("Unhandled server error")
        payload = {
            "error": {
                "code": "server_error",
                "message": "The analysis service hit an unexpected problem. Retry the request.",
                "retryable": True,
                "details": {},
            }
        }
        return jsonify(payload), 500

    return app


app = create_app()


if __name__ == "__main__":
    logger.info("SEMAURA backend on http://%s:%s (frontend origins: %s)", HOST, PORT, ", ".join(FRONTEND_ORIGINS))
    logger.info("Uploads: %s", UPLOAD_DIR)
    logger.info("Study materials: %s (limit %s MB)", MATERIAL_DIR, MAX_MATERIAL_MB)
    logger.info("PYQ papers: %s (limit %s MB)", PYQ_DIR, MAX_PYQ_MB)
    logger.info("Database: %s", DATABASE_PATH)
    logger.info(
        "AI analysis: %s (model %s at %s)",
        "configured" if LLM_API_KEY else "not configured — local text analysis will be used",
        LLM_MODEL,
        LLM_BASE_URL,
    )
    app.run(host=HOST, port=PORT, debug=False, threaded=True)
