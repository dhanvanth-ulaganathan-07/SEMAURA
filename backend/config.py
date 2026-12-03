"""Runtime settings for the SEMAURA syllabus backend.

Values come from ``backend/.env`` (if present) or the process environment.
Relative paths resolve inside ``backend/`` so uploads and the SQLite file never
land inside the Vite frontend source tree.
"""

from __future__ import annotations

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent


def _load_env(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_env(BACKEND_DIR / ".env")


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


def _path(name: str, default: str) -> Path:
    value = Path(env(name, default)).expanduser()
    if not value.is_absolute():
        value = BACKEND_DIR / value
    return value.resolve()


DATABASE_PATH = _path("DATABASE_PATH", "database/semaura.db")
UPLOAD_DIR = _path("UPLOAD_DIR", "uploads")

MAX_UPLOAD_MB = env_int("MAX_UPLOAD_MB", 25)
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024

# --- Study materials (Phase 4.1) -------------------------------------------
# PDF, DOCX and TXT uploads whose text is extracted locally. No AI key is used.
MATERIAL_DIR = _path("MATERIAL_DIR", "uploads/materials")
MAX_MATERIAL_MB = max(1, env_int("MAX_MATERIAL_MB", 25))
MAX_MATERIAL_BYTES = MAX_MATERIAL_MB * 1024 * 1024
MATERIAL_PREVIEW_CHARS = max(500, env_int("MATERIAL_PREVIEW_CHARS", 12_000))
MATERIAL_MAX_TEXT_CHARS = max(10_000, env_int("MATERIAL_MAX_TEXT_CHARS", 2_000_000))

# --- Previous year question papers (Phase 4.2) ------------------------------
# PDF exam papers read and compared locally. No AI key is used in this module.
PYQ_DIR = _path("PYQ_DIR", "uploads/pyq")
MAX_PYQ_MB = max(1, env_int("MAX_PYQ_MB", 25))
MAX_PYQ_BYTES = MAX_PYQ_MB * 1024 * 1024
PYQ_MAX_TEXT_CHARS = max(20_000, env_int("PYQ_MAX_TEXT_CHARS", 3_000_000))
# Two questions are grouped as similar only above both these scores.
PYQ_SIMILARITY_THRESHOLD = min(0.95, max(0.5, env_float("PYQ_SIMILARITY_THRESHOLD", 0.72)))
PYQ_MAPPING_THRESHOLD = min(0.9, max(0.1, env_float("PYQ_MAPPING_THRESHOLD", 0.28)))
PYQ_MIN_QUESTION_CHARS = max(5, env_int("PYQ_MIN_QUESTION_CHARS", 20))
PYQ_MAX_QUESTION_CHARS = max(600, env_int("PYQ_MAX_QUESTION_CHARS", 2000))

# --- Question bank and practice engine (Phase 4.3) --------------------------
QB_MIN_QUESTION_CHARS = max(10, env_int("QB_MIN_QUESTION_CHARS", 20))
QB_MAX_QUESTION_CHARS = max(400, env_int("QB_MAX_QUESTION_CHARS", 2000))
QB_MAX_GENERATE = max(1, min(50, env_int("QB_MAX_GENERATE", 20)))
QB_TOKENS_GENERATE = max(600, env_int("QB_TOKENS_GENERATE", 4000))
# Generated wording that repeats an existing question above this score is dropped.
QB_DUPLICATE_THRESHOLD = min(0.95, max(0.5, env_float("QB_DUPLICATE_THRESHOLD", 0.82)))
QB_MATERIAL_CONTEXT_CHARS = max(0, env_int("QB_MATERIAL_CONTEXT_CHARS", 6000))
QB_PYQ_CONTEXT_QUESTIONS = max(0, env_int("QB_PYQ_CONTEXT_QUESTIONS", 8))
PRACTICE_MAX_QUESTIONS = max(1, min(200, env_int("PRACTICE_MAX_QUESTIONS", 100)))

OCR_ENABLED = env_bool("OCR_ENABLED", True)
OCR_LANG = env("OCR_LANG", "eng")
OCR_DPI = env_int("OCR_DPI", 300)

# Accept the Freebuff/OpenAI-compatible key names so the backend can be pointed
# at any compatible provider without code changes.
LLM_API_KEY = env("LLM_API_KEY") or env("OPENAI_API_KEY")
LLM_BASE_URL = env("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
LLM_MODEL = env("LLM_MODEL", "gpt-4o-mini")
LLM_TIMEOUT_SECONDS = env_int("LLM_TIMEOUT_SECONDS", 90)
LLM_CHUNK_CHARS = max(4000, env_int("LLM_CHUNK_CHARS", 16_000))
LLM_MAX_CHUNKS = max(1, env_int("LLM_MAX_CHUNKS", 8))

# --- AI tutor engine -------------------------------------------------------
AI_TIMEOUT_SECONDS = max(10, env_int("AI_TIMEOUT_SECONDS", 120))
AI_TEMPERATURE = env_float("AI_TEMPERATURE", 0.35)
AI_CACHE_ENABLED = env_bool("AI_CACHE_ENABLED", True)
AI_TOKENS_EXPLAIN = env_int("AI_TOKENS_EXPLAIN", 2400)
AI_TOKENS_2_MARK = env_int("AI_TOKENS_2_MARK", 500)
AI_TOKENS_8_MARK = env_int("AI_TOKENS_8_MARK", 1400)
AI_TOKENS_16_MARK = env_int("AI_TOKENS_16_MARK", 2600)
AI_TOKENS_QUESTIONS = env_int("AI_TOKENS_QUESTIONS", 2200)
AI_TOKENS_REVISION = env_int("AI_TOKENS_REVISION", 1500)
AI_TOKENS_CHAT = env_int("AI_TOKENS_CHAT", 1000)
CHAT_HISTORY_LIMIT = max(2, env_int("CHAT_HISTORY_LIMIT", 12))
CHAT_MESSAGE_MAX_CHARS = max(200, env_int("CHAT_MESSAGE_MAX_CHARS", 4000))

FRONTEND_ORIGINS = [item.strip() for item in env("FRONTEND_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173").split(",") if item.strip()]

HOST = env("HOST", "127.0.0.1")
PORT = env_int("PORT", 5000)
# Some shells export PORT=0; the documented local endpoint is 5000.
if not 1 <= PORT <= 65535:
    PORT = 5000
