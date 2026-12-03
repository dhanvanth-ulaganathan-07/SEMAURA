"""SQLite persistence for subjects, syllabus documents and the topic tree.

One connection per query keeps the Flask request threads independent. WAL mode
lets the background analysis thread write while the API keeps serving reads.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator, Sequence

from config import DATABASE_PATH


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id                 TEXT PRIMARY KEY,
    name               TEXT NOT NULL,
    email              TEXT NOT NULL UNIQUE,
    password_hash      TEXT NOT NULL,
    role               TEXT NOT NULL DEFAULT 'student',
    semester           TEXT NOT NULL DEFAULT '',
    college            TEXT NOT NULL DEFAULT '',
    department         TEXT NOT NULL DEFAULT '',
    password_hint      TEXT NOT NULL DEFAULT '',
    must_change_password INTEGER NOT NULL DEFAULT 0,
    account_status     TEXT NOT NULL DEFAULT 'active',
    blocked_at         TEXT,
    blocked_by         TEXT REFERENCES users(id) ON DELETE SET NULL,
    block_reason       TEXT NOT NULL DEFAULT '',
    block_note         TEXT NOT NULL DEFAULT '',
    block_disclose     INTEGER NOT NULL DEFAULT 0,
    unblocked_at       TEXT,
    unblocked_by       TEXT REFERENCES users(id) ON DELETE SET NULL,
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subjects (
    id            TEXT PRIMARY KEY,
    user_id       TEXT REFERENCES users(id) ON DELETE CASCADE,
    name          TEXT NOT NULL,
    code          TEXT NOT NULL DEFAULT '',
    semester      TEXT NOT NULL DEFAULT '',
    exam_date     TEXT,
    discipline    TEXT NOT NULL DEFAULT 'algorithms',
    name_source   TEXT NOT NULL DEFAULT 'filename',
    meta          TEXT NOT NULL DEFAULT '{}',
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    id                    TEXT PRIMARY KEY,
    subject_id            TEXT NOT NULL UNIQUE REFERENCES subjects(id) ON DELETE CASCADE,
    filename              TEXT NOT NULL,
    stored_name           TEXT NOT NULL,
    size                  INTEGER NOT NULL,
    sha256                TEXT NOT NULL,
    page_count            INTEGER,
    status                TEXT NOT NULL,
    stage                 INTEGER NOT NULL DEFAULT 2,
    message               TEXT NOT NULL DEFAULT '',
    needs_ocr             INTEGER NOT NULL DEFAULT 0,
    ocr_used              INTEGER NOT NULL DEFAULT 0,
    parser                TEXT,
    warnings              TEXT NOT NULL DEFAULT '[]',
    requires_verification INTEGER NOT NULL DEFAULT 0,
    error_code            TEXT,
    error_message         TEXT,
    text_chars            INTEGER NOT NULL DEFAULT 0,
    meta                  TEXT NOT NULL DEFAULT '{}',
    created_at            TEXT NOT NULL,
    updated_at            TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS documents_subject_sha
    ON documents (subject_id, sha256);

CREATE TABLE IF NOT EXISTS units (
    id                  TEXT PRIMARY KEY,
    subject_id          TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    document_id         TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    unit_number         INTEGER NOT NULL,
    title               TEXT NOT NULL,
    position            INTEGER NOT NULL,
    needs_verification  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS topics (
    id           TEXT PRIMARY KEY,
    unit_id      TEXT NOT NULL REFERENCES units(id) ON DELETE CASCADE,
    name         TEXT NOT NULL,
    position     INTEGER NOT NULL,
    status       TEXT NOT NULL DEFAULT 'not-started',
    needs_review INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS subtopics (
    id        TEXT PRIMARY KEY,
    topic_id  TEXT NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    name      TEXT NOT NULL,
    position  INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS units_subject ON units (subject_id, position);
CREATE INDEX IF NOT EXISTS topics_unit ON topics (unit_id, position);
CREATE INDEX IF NOT EXISTS subtopics_topic ON subtopics (topic_id, position);

-- Phase 3: generated tutor content, conversations and saved answers.

CREATE TABLE IF NOT EXISTS generated_content (
    id          TEXT PRIMARY KEY,
    subject_id  TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    topic_id    TEXT NOT NULL DEFAULT '',
    unit_id     TEXT NOT NULL DEFAULT '',
    mode        TEXT NOT NULL,
    cache_key   TEXT NOT NULL,
    title       TEXT NOT NULL,
    payload     TEXT NOT NULL,
    source_type TEXT NOT NULL DEFAULT 'general_ai_knowledge',
    warnings    TEXT NOT NULL DEFAULT '[]',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS generated_content_unique
    ON generated_content (subject_id, topic_id, unit_id, mode, cache_key);

CREATE TABLE IF NOT EXISTS chat_sessions (
    id         TEXT PRIMARY KEY,
    client_id  TEXT NOT NULL,
    subject_id TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    topic_id   TEXT NOT NULL,
    unit_id    TEXT NOT NULL DEFAULT '',
    title      TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS chat_sessions_owner
    ON chat_sessions (client_id, subject_id, topic_id);

CREATE TABLE IF NOT EXISTS chat_messages (
    id         TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
    role       TEXT NOT NULL,
    text       TEXT NOT NULL,
    blocks     TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS chat_messages_session
    ON chat_messages (session_id, created_at);

CREATE TABLE IF NOT EXISTS saved_answers (
    id          TEXT PRIMARY KEY,
    client_id   TEXT NOT NULL,
    subject_id  TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    topic_id    TEXT NOT NULL DEFAULT '',
    unit_id     TEXT NOT NULL DEFAULT '',
    mode        TEXT NOT NULL,
    title       TEXT NOT NULL,
    payload     TEXT NOT NULL,
    source_type TEXT NOT NULL,
    warnings    TEXT NOT NULL DEFAULT '[]',
    created_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS saved_answers_owner
    ON saved_answers (client_id, subject_id, created_at);

-- Phase 4.1: uploaded study materials (PDF, DOCX, TXT) with extracted text.

CREATE TABLE IF NOT EXISTS study_materials (
    id             TEXT PRIMARY KEY,
    subject_id     TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    unit_id        TEXT REFERENCES units(id) ON DELETE SET NULL,
    original_name  TEXT NOT NULL,
    stored_name    TEXT NOT NULL UNIQUE,
    file_type      TEXT NOT NULL,
    mime_type      TEXT NOT NULL DEFAULT '',
    size           INTEGER NOT NULL,
    page_count     INTEGER,
    status         TEXT NOT NULL,
    message        TEXT NOT NULL DEFAULT '',
    error_code     TEXT,
    error_message  TEXT,
    extracted_text TEXT NOT NULL DEFAULT '',
    text_chars     INTEGER NOT NULL DEFAULT 0,
    warnings       TEXT NOT NULL DEFAULT '[]',
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS study_materials_subject
    ON study_materials (subject_id, created_at);

CREATE INDEX IF NOT EXISTS study_materials_status
    ON study_materials (status);

-- Phase 4.2: previous year question papers, extracted questions and repeat groups.

CREATE TABLE IF NOT EXISTS pyq_papers (
    id             TEXT PRIMARY KEY,
    subject_id     TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    original_name  TEXT NOT NULL,
    stored_name    TEXT NOT NULL UNIQUE,
    size           INTEGER NOT NULL,
    sha256         TEXT NOT NULL,
    exam_year      INTEGER NOT NULL,
    exam_term      TEXT NOT NULL DEFAULT '',
    page_count     INTEGER,
    status         TEXT NOT NULL,
    message        TEXT NOT NULL DEFAULT '',
    error_code     TEXT,
    error_message  TEXT,
    text_chars     INTEGER NOT NULL DEFAULT 0,
    question_count INTEGER NOT NULL DEFAULT 0,
    warnings       TEXT NOT NULL DEFAULT '[]',
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS pyq_papers_subject_sha
    ON pyq_papers (subject_id, sha256);

CREATE INDEX IF NOT EXISTS pyq_papers_subject_year
    ON pyq_papers (subject_id, exam_year, created_at);

CREATE TABLE IF NOT EXISTS pyq_questions (
    id                 TEXT PRIMARY KEY,
    paper_id           TEXT NOT NULL REFERENCES pyq_papers(id) ON DELETE CASCADE,
    subject_id         TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    number             TEXT NOT NULL,
    text               TEXT NOT NULL,
    marks              INTEGER,
    section            TEXT NOT NULL DEFAULT '',
    page               INTEGER,
    unit_id            TEXT REFERENCES units(id) ON DELETE SET NULL,
    unit_number        INTEGER,
    unit_title         TEXT NOT NULL DEFAULT '',
    topic_id           TEXT REFERENCES topics(id) ON DELETE SET NULL,
    topic_name         TEXT NOT NULL DEFAULT '',
    mapping_confidence REAL NOT NULL DEFAULT 0,
    needs_review       INTEGER NOT NULL DEFAULT 0,
    review_reason      TEXT NOT NULL DEFAULT '',
    position           INTEGER NOT NULL DEFAULT 0,
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS pyq_questions_paper
    ON pyq_questions (paper_id, position);

CREATE INDEX IF NOT EXISTS pyq_questions_subject
    ON pyq_questions (subject_id, created_at);

CREATE TABLE IF NOT EXISTS pyq_groups (
    id           TEXT PRIMARY KEY,
    subject_id   TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    signature    TEXT NOT NULL,
    kind         TEXT NOT NULL,
    label        TEXT NOT NULL,
    confidence   REAL NOT NULL DEFAULT 0,
    method       TEXT NOT NULL DEFAULT 'tf-idf cosine with token overlap',
    unit_title   TEXT NOT NULL DEFAULT '',
    topic_name   TEXT NOT NULL DEFAULT '',
    marks        INTEGER,
    review_state TEXT NOT NULL DEFAULT 'unreviewed',
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS pyq_groups_signature
    ON pyq_groups (subject_id, signature);

CREATE INDEX IF NOT EXISTS pyq_groups_subject_kind
    ON pyq_groups (subject_id, kind);

CREATE TABLE IF NOT EXISTS pyq_group_items (
    group_id    TEXT NOT NULL REFERENCES pyq_groups(id) ON DELETE CASCADE,
    question_id TEXT NOT NULL REFERENCES pyq_questions(id) ON DELETE CASCADE,
    similarity  REAL NOT NULL DEFAULT 1,
    PRIMARY KEY (group_id, question_id)
);

CREATE INDEX IF NOT EXISTS pyq_group_items_question
    ON pyq_group_items (question_id);

-- Phase 4.3: question bank, practice sets, sessions, answers and results.

CREATE TABLE IF NOT EXISTS question_bank (
    id                      TEXT PRIMARY KEY,
    subject_id              TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    unit_id                 TEXT REFERENCES units(id) ON DELETE SET NULL,
    topic_id                TEXT REFERENCES topics(id) ON DELETE SET NULL,
    unit_number             INTEGER,
    unit_title              TEXT NOT NULL DEFAULT '',
    topic_name              TEXT NOT NULL DEFAULT '',
    subtopic_name           TEXT NOT NULL DEFAULT '',
    text                    TEXT NOT NULL,
    marks                   INTEGER,
    difficulty              TEXT NOT NULL DEFAULT 'medium',
    question_type           TEXT NOT NULL DEFAULT 'short_answer',
    source                  TEXT NOT NULL,
    source_pyq_question_id  TEXT UNIQUE REFERENCES pyq_questions(id) ON DELETE CASCADE,
    source_paper_id         TEXT REFERENCES pyq_papers(id) ON DELETE SET NULL,
    source_year             INTEGER,
    explanation             TEXT NOT NULL DEFAULT '',
    answer_reference        TEXT NOT NULL DEFAULT '',
    options                 TEXT NOT NULL DEFAULT '[]',
    correct_option          TEXT NOT NULL DEFAULT '',
    review_status           TEXT NOT NULL DEFAULT 'approved',
    fingerprint             TEXT NOT NULL DEFAULT '',
    created_at              TEXT NOT NULL,
    updated_at              TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS question_bank_subject
    ON question_bank (subject_id, created_at);

CREATE INDEX IF NOT EXISTS question_bank_scope
    ON question_bank (subject_id, unit_id, topic_id);

CREATE INDEX IF NOT EXISTS question_bank_marks
    ON question_bank (subject_id, marks);

CREATE INDEX IF NOT EXISTS question_bank_source
    ON question_bank (subject_id, source);

CREATE TABLE IF NOT EXISTS practice_sets (
    id              TEXT PRIMARY KEY,
    subject_id      TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    title           TEXT NOT NULL,
    config          TEXT NOT NULL DEFAULT '{}',
    question_count  INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS practice_sets_subject
    ON practice_sets (subject_id, created_at);

CREATE TABLE IF NOT EXISTS practice_set_questions (
    set_id       TEXT NOT NULL REFERENCES practice_sets(id) ON DELETE CASCADE,
    question_id  TEXT NOT NULL REFERENCES question_bank(id) ON DELETE CASCADE,
    position     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (set_id, question_id)
);

CREATE INDEX IF NOT EXISTS practice_set_questions_question
    ON practice_set_questions (question_id);

CREATE TABLE IF NOT EXISTS practice_sessions (
    id            TEXT PRIMARY KEY,
    set_id        TEXT REFERENCES practice_sets(id) ON DELETE CASCADE,
    subject_id    TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    title         TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL DEFAULT 'in_progress',
    started_at    TEXT NOT NULL,
    submitted_at  TEXT,
    updated_at    TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS practice_sessions_subject
    ON practice_sessions (subject_id, started_at);

CREATE INDEX IF NOT EXISTS practice_sessions_set
    ON practice_sessions (set_id);

CREATE TABLE IF NOT EXISTS practice_session_questions (
    id               TEXT PRIMARY KEY,
    session_id       TEXT NOT NULL REFERENCES practice_sessions(id) ON DELETE CASCADE,
    question_id      TEXT REFERENCES question_bank(id) ON DELETE SET NULL,
    position         INTEGER NOT NULL DEFAULT 0,
    source           TEXT NOT NULL DEFAULT 'manual',
    number           TEXT NOT NULL DEFAULT '',
    text             TEXT NOT NULL,
    marks            INTEGER,
    difficulty       TEXT NOT NULL DEFAULT 'medium',
    question_type    TEXT NOT NULL DEFAULT 'short_answer',
    topic_id         TEXT,
    topic_name       TEXT NOT NULL DEFAULT '',
    unit_title       TEXT NOT NULL DEFAULT '',
    answer_reference TEXT NOT NULL DEFAULT '',
    options          TEXT NOT NULL DEFAULT '[]',
    correct_option   TEXT NOT NULL DEFAULT '',
    source_year      INTEGER
);

CREATE INDEX IF NOT EXISTS practice_session_questions_session
    ON practice_session_questions (session_id, position);

CREATE TABLE IF NOT EXISTS practice_answers (
    id                   TEXT PRIMARY KEY,
    session_id           TEXT NOT NULL REFERENCES practice_sessions(id) ON DELETE CASCADE,
    session_question_id  TEXT NOT NULL REFERENCES practice_session_questions(id) ON DELETE CASCADE,
    answer               TEXT NOT NULL DEFAULT '',
    selected_option      TEXT NOT NULL DEFAULT '',
    marked_for_review    INTEGER NOT NULL DEFAULT 0,
    created_at           TEXT NOT NULL,
    updated_at           TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS practice_answers_unique
    ON practice_answers (session_question_id);

CREATE INDEX IF NOT EXISTS practice_answers_session
    ON practice_answers (session_id);

CREATE TABLE IF NOT EXISTS practice_results (
    id                  TEXT PRIMARY KEY,
    session_id          TEXT NOT NULL UNIQUE REFERENCES practice_sessions(id) ON DELETE CASCADE,
    subject_id          TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    total_questions     INTEGER NOT NULL DEFAULT 0,
    attempted           INTEGER NOT NULL DEFAULT 0,
    unanswered          INTEGER NOT NULL DEFAULT 0,
    marked_for_review   INTEGER NOT NULL DEFAULT 0,
    mcq_total           INTEGER NOT NULL DEFAULT 0,
    mcq_attempted       INTEGER NOT NULL DEFAULT 0,
    mcq_correct         INTEGER NOT NULL DEFAULT 0,
    mcq_incorrect       INTEGER NOT NULL DEFAULT 0,
    scorable_questions  INTEGER NOT NULL DEFAULT 0,
    marks_available     INTEGER NOT NULL DEFAULT 0,
    marks_obtained      REAL NOT NULL DEFAULT 0,
    breakdown           TEXT NOT NULL DEFAULT '{}',
    created_at          TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS practice_results_subject
    ON practice_results (subject_id, created_at);

-- Phase 4.4: progress intelligence and exam rescue.
-- The syllabus stays the authority for not-started / learning / completed;
-- ``needs_revision`` is stored here as an overlay so the two never disagree.

CREATE TABLE IF NOT EXISTS topic_progress (
    id              TEXT PRIMARY KEY,
    subject_id      TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    unit_id         TEXT NOT NULL REFERENCES units(id) ON DELETE CASCADE,
    topic_id        TEXT NOT NULL UNIQUE REFERENCES topics(id) ON DELETE CASCADE,
    needs_revision  INTEGER NOT NULL DEFAULT 0,
    last_studied_at TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS topic_progress_subject
    ON topic_progress (subject_id, needs_revision);

CREATE INDEX IF NOT EXISTS topic_progress_unit
    ON topic_progress (unit_id);

-- Only study activity the student actually logged. Time is never invented.

CREATE TABLE IF NOT EXISTS study_activities (
    id            TEXT PRIMARY KEY,
    subject_id    TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    unit_id       TEXT REFERENCES units(id) ON DELETE SET NULL,
    topic_id      TEXT REFERENCES topics(id) ON DELETE SET NULL,
    kind          TEXT NOT NULL,
    minutes       INTEGER NOT NULL DEFAULT 0,
    note          TEXT NOT NULL DEFAULT '',
    duplicate_key TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS study_activities_duplicate
    ON study_activities (subject_id, duplicate_key)
    WHERE duplicate_key <> '';

CREATE INDEX IF NOT EXISTS study_activities_subject
    ON study_activities (subject_id, created_at);

CREATE INDEX IF NOT EXISTS study_activities_topic
    ON study_activities (topic_id, created_at);

CREATE TABLE IF NOT EXISTS exam_plans (
    id            TEXT PRIMARY KEY,
    subject_id    TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    exam_date     TEXT NOT NULL,
    daily_minutes INTEGER NOT NULL,
    intensity     TEXT NOT NULL DEFAULT 'balanced',
    status        TEXT NOT NULL DEFAULT 'active',
    summary       TEXT NOT NULL DEFAULT '{}',
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS exam_plans_subject
    ON exam_plans (subject_id, created_at);

CREATE TABLE IF NOT EXISTS exam_plan_tasks (
    id             TEXT PRIMARY KEY,
    plan_id        TEXT NOT NULL REFERENCES exam_plans(id) ON DELETE CASCADE,
    subject_id     TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    position       INTEGER NOT NULL DEFAULT 0,
    day            INTEGER NOT NULL DEFAULT 1,
    unit_id        TEXT REFERENCES units(id) ON DELETE SET NULL,
    topic_id       TEXT REFERENCES topics(id) ON DELETE SET NULL,
    unit_title     TEXT NOT NULL DEFAULT '',
    topic_title    TEXT NOT NULL DEFAULT '',
    priority_score REAL NOT NULL DEFAULT 0,
    priority_band  TEXT NOT NULL DEFAULT 'medium',
    minutes        INTEGER NOT NULL DEFAULT 0,
    activity       TEXT NOT NULL DEFAULT '',
    reason         TEXT NOT NULL DEFAULT '',
    status         TEXT NOT NULL DEFAULT 'pending',
    completed_at   TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS exam_plan_tasks_plan
    ON exam_plan_tasks (plan_id, position);

CREATE INDEX IF NOT EXISTS exam_plan_tasks_status
    ON exam_plan_tasks (plan_id, status);

CREATE TABLE IF NOT EXISTS exam_plan_revisions (
    id         TEXT PRIMARY KEY,
    plan_id    TEXT NOT NULL REFERENCES exam_plans(id) ON DELETE CASCADE,
    sequence   INTEGER NOT NULL,
    reason     TEXT NOT NULL,
    detail     TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS exam_plan_revisions_plan
    ON exam_plan_revisions (plan_id, sequence);

-- Account status audit log for admin block/unblock actions.

CREATE TABLE IF NOT EXISTS account_status_audit (
    id            TEXT PRIMARY KEY,
    user_id       TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    action        TEXT NOT NULL,
    reason        TEXT NOT NULL DEFAULT '',
    note          TEXT NOT NULL DEFAULT '',
    disclosed     INTEGER NOT NULL DEFAULT 0,
    performed_by  TEXT REFERENCES users(id) ON DELETE SET NULL,
    performed_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS account_status_audit_user
    ON account_status_audit (user_id, performed_at);
"""


def connect() -> sqlite3.Connection:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(DATABASE_PATH), timeout=20)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    connection = connect()
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def query_all(sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
    connection = connect()
    try:
        rows = connection.execute(sql, tuple(params)).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()


def query_one(sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
    connection = connect()
    try:
        row = connection.execute(sql, tuple(params)).fetchone()
        return dict(row) if row else None
    finally:
        connection.close()


def execute(sql: str, params: Sequence[Any] = ()) -> int:
    connection = connect()
    try:
        cursor = connection.execute(sql, tuple(params))
        connection.commit()
        return cursor.rowcount
    finally:
        connection.close()


def init_db() -> None:
    with transaction() as connection:
        connection.executescript(SCHEMA)
        # Migration: add user_id to subjects if an older database is in use.
        columns = [row[1] for row in connection.execute("PRAGMA table_info(subjects)").fetchall()]
        if "user_id" not in columns:
            connection.execute("ALTER TABLE subjects ADD COLUMN user_id TEXT REFERENCES users(id) ON DELETE CASCADE")
        # Migration: add password_version to users for session rotation.
        user_columns = [row[1] for row in connection.execute("PRAGMA table_info(users)").fetchall()]
        if "password_version" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN password_version INTEGER NOT NULL DEFAULT 0")
        # Migration: account blocking fields.
        if "account_status" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN account_status TEXT NOT NULL DEFAULT 'active'")
        if "blocked_at" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN blocked_at TEXT")
        if "blocked_by" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN blocked_by TEXT")
        if "block_reason" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN block_reason TEXT NOT NULL DEFAULT ''")
        if "block_note" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN block_note TEXT NOT NULL DEFAULT ''")
        if "block_disclose" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN block_disclose INTEGER NOT NULL DEFAULT 0")
        if "unblocked_at" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN unblocked_at TEXT")
        if "unblocked_by" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN unblocked_by TEXT")
        # Index for ownership lookups.
        connection.execute("CREATE INDEX IF NOT EXISTS subjects_user ON subjects (user_id, created_at)")
        # A server stop during analysis must not leave a document stuck forever.
        connection.execute(
            """
            UPDATE documents
               SET status = 'failed',
                   error_code = 'processing_interrupted',
                   error_message = 'Processing was interrupted when the analysis service stopped. Upload the PDF again to retry.',
                   message = 'Processing was interrupted.',
                   updated_at = ?
             WHERE status = 'processing'
            """,
            (_now_iso(),),
        )
        # Same guarantee for study materials: no record stuck in processing.
        connection.execute(
            """
            UPDATE study_materials
               SET status = 'failed',
                   error_code = 'processing_interrupted',
                   error_message = 'Text extraction was interrupted when the service stopped. Upload the document again to retry.',
                   message = 'Text extraction was interrupted.',
                   updated_at = ?
             WHERE status = 'processing'
            """,
            (_now_iso(),),
        )
