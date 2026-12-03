"""Progress Intelligence: one shared source of truth for study progress.

Completion comes from the uploaded syllabus (a topic the student marked
completed), study time only from activity that was logged, and mastery only from
practice answers that were actually submitted. Completion and mastery stay
separate: a completed topic with no scored practice evidence reports
"insufficient practice data" instead of an invented score.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any

from database.db import query_one, transaction
from errors import NotFound, ValidationError
from models import progress as progress_model
from models import subject as subject_model
from models.subject import now_iso
from models import syllabus as syllabus_model
from models.progress import (
    ACTIVITY_KINDS,
    DUPLICATE_KEY_RE,
    PROGRESS_STATUSES,
    TOPIC_TO_STATUS,
    activity_payload,
)

REVISION_STALE_DAYS = 21
LOW_ACCURACY = 0.5
LOW_CONFIDENCE_ATTEMPTS = 3
STRONG_CONFIDENCE_ATTEMPTS = 8
MIN_ACTIVITY_MINUTES = 1
MAX_ACTIVITY_MINUTES = 600
MAX_NOTE_CHARS = 300

STATUS_LABELS = {
    "not_started": "Not started",
    "in_progress": "In progress",
    "completed": "Completed",
    "needs_revision": "Needs revision",
}

_TOPIC_SCOPE = """
    SELECT t.id AS topic_id, t.name AS topic_name, t.status,
           u.id AS unit_id, u.unit_number, u.title AS unit_title
      FROM topics t
      JOIN units u ON u.id = t.unit_id
     WHERE t.id = ? AND u.subject_id = ?
"""


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #

def _today() -> date:
    return datetime.now(timezone.utc).date()


def _date_from(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def days_remaining(exam_date: str | None) -> int | None:
    target = _date_from(exam_date)
    if target is None:
        return None
    return (target - _today()).days


def _empty_stats() -> dict[str, Any]:
    return {
        "attempts": 0,
        "mcqAttempts": 0,
        "mcqScorable": 0,
        "mcqCorrect": 0,
        "mcqIncorrect": 0,
        "mcqUnscored": 0,
        "writtenAttempts": 0,
        "accuracy": None,
    }


def _practice_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    stats = _empty_stats()
    for row in rows:
        answered = bool(
            (row["answer"] or "").strip() or (row["selected_option"] or "").strip()
        )
        if not answered:
            continue
        stats["attempts"] += 1
        if row["question_type"] != "multiple_choice":
            stats["writtenAttempts"] += 1
            continue
        stats["mcqAttempts"] += 1
        key = (row["correct_option"] or "").strip().upper()
        selected = (row["selected_option"] or "").strip().upper()
        if not key:
            stats["mcqUnscored"] += 1
        elif selected == key:
            stats["mcqScorable"] += 1
            stats["mcqCorrect"] += 1
        else:
            stats["mcqScorable"] += 1
            stats["mcqIncorrect"] += 1
    if stats["mcqScorable"]:
        stats["accuracy"] = round(stats["mcqCorrect"] / stats["mcqScorable"], 4)
    return stats


def _require_subject(subject_id: str) -> dict[str, Any]:
    subject = subject_model.get_subject(subject_id)
    if not subject:
        raise NotFound("That subject no longer exists. Refresh the subject library.")
    return subject


def _scope(subject_id: str, topic_id: str) -> dict[str, Any]:
    if not subject_id:
        raise ValidationError("Choose a subject before opening a topic's progress.")
    _require_subject(subject_id)
    row = query_one(_TOPIC_SCOPE, (topic_id, subject_id))
    if not row:
        raise NotFound("That topic is not part of this subject's syllabus.")
    return row


def _progress_status(topic: dict[str, Any], overlay: dict[str, Any] | None) -> str:
    if overlay and overlay["needs_revision"]:
        return "needs_revision"
    return TOPIC_TO_STATUS.get(topic["status"], "not_started")


def _mastery(status: str, stats: dict[str, Any]) -> dict[str, Any]:
    """Transparent mastery: only scored multiple-choice evidence can prove it."""
    completion = {
        "completed": 1.0,
        "in_progress": 0.5,
        "needs_revision": 0.5,
        "not_started": 0.0,
    }[status]
    evidence = {
        "mcqAttempts": stats["mcqAttempts"],
        "mcqScorable": stats["mcqScorable"],
        "mcqCorrect": stats["mcqCorrect"],
        "mcqIncorrect": stats["mcqIncorrect"],
        "writtenAttempts": stats["writtenAttempts"],
    }
    scorable = stats["mcqScorable"]
    if scorable <= 0:
        return {
            "score": None,
            "confidence": "unavailable",
            "note": (
                "Insufficient practice data — no multiple-choice answer with a "
                "stored key has been submitted yet."
            ),
            "evidence": evidence,
        }
    accuracy = stats["mcqCorrect"] / scorable
    score = round(100 * (0.7 * accuracy + 0.3 * completion), 1)
    if scorable < LOW_CONFIDENCE_ATTEMPTS:
        confidence = "low"
        note = f"Only {scorable} scored attempt(s) — an early signal, not mastery."
    elif scorable < STRONG_CONFIDENCE_ATTEMPTS:
        confidence = "medium"
        note = f"Based on {scorable} scored attempt(s)."
    else:
        confidence = "high"
        note = f"Based on {scorable} scored attempt(s)."
    return {
        "score": score,
        "confidence": confidence,
        "note": note,
        "evidence": evidence,
    }


def _weak_reasons(
    status: str,
    stats: dict[str, Any],
    last_studied_at: str | None,
    now: datetime,
) -> list[str]:
    reasons: list[str] = []
    if status == "not_started":
        reasons.append("Not started")
    elif status == "in_progress":
        reasons.append("Still incomplete")
    elif status == "needs_revision":
        reasons.append("Marked as needing revision")
    if stats["mcqScorable"] and stats["accuracy"] is not None:
        if stats["accuracy"] < LOW_ACCURACY:
            reasons.append(
                f"Low multiple-choice accuracy ({round(stats['accuracy'] * 100)}%)"
            )
    if stats["mcqIncorrect"] >= 2:
        reasons.append(f"{stats['mcqIncorrect']} incorrect multiple-choice answers")
    last = _date_from(last_studied_at)
    if last is not None and status != "not_started":
        gap = (now.date() - last).days
        if gap > REVISION_STALE_DAYS:
            reasons.append(f"Not revised for {gap} days")
    return reasons


def _recommendation(status: str, mastery: dict[str, Any], weak: bool) -> str:
    if status == "not_started":
        return "Learn this topic first — open the study workspace for it."
    if status == "needs_revision":
        return "Review this topic, then attempt one practice set on it."
    if status == "in_progress":
        return "Finish the concept, then write one timed answer from memory."
    if mastery["score"] is None:
        return "Add multiple-choice practice so mastery can be measured."
    if weak:
        return "Practise this topic again — completion alone is not mastery."
    return "Keep it warm with one short revision pass before the exam."


# --------------------------------------------------------------------------- #
# Payloads
# --------------------------------------------------------------------------- #

def _context(subject_id: str) -> dict[str, Any]:
    """Load every piece of evidence for a subject with one pass per table."""
    practice_rows = progress_model.practice_answer_rows(subject_id)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in practice_rows:
        grouped.setdefault(row["topic_id"] or "", []).append(row)
    return {
        "progress": progress_model.progress_rows(subject_id),
        "practiceRows": practice_rows,
        "practice": grouped,
        "activities": progress_model.activity_totals(subject_id),
        "materials": progress_model.ready_material_units(subject_id),
        "materialCount": progress_model.ready_material_count(subject_id),
        "saved": progress_model.saved_answer_counts(subject_id),
        "sessions": progress_model.submitted_session_count(subject_id),
    }


def _topic_entry(
    unit: dict[str, Any],
    topic: dict[str, Any],
    context: dict[str, Any],
    position: int,
    now: datetime,
) -> dict[str, Any]:
    topic_id = topic["id"]
    overlay = context["progress"].get(topic_id)
    status = _progress_status(topic, overlay)
    stats = _practice_stats(context["practice"].get(topic_id, []))
    activity = context["activities"].get(topic_id, {})
    last_studied = activity.get("last_at") or (
        overlay["last_studied_at"] if overlay else None
    )
    mastery = _mastery(status, stats)
    reasons = _weak_reasons(status, stats, last_studied, now)
    return {
        "topicId": topic_id,
        "topicName": topic["name"],
        "unitId": unit["id"],
        "unitNumber": unit["unitNumber"],
        "unitTitle": unit["unitTitle"],
        "position": position,
        "status": status,
        "statusLabel": STATUS_LABELS[status],
        "weak": {"isWeak": bool(reasons), "reasons": reasons},
        "mastery": mastery,
        "practice": stats,
        "study": {
            "sessions": int(activity.get("sessions") or 0),
            "minutes": int(activity.get("minutes") or 0),
            "revisionSessions": int(activity.get("revision_sessions") or 0),
            "lastStudiedAt": last_studied,
            "savedAnswers": context["saved"].get(topic_id, 0),
            "hasMaterial": unit["id"] in context["materials"],
        },
        "recommendation": _recommendation(status, mastery, bool(reasons)),
    }


def _topic_entries(
    units: list[dict[str, Any]], context: dict[str, Any], now: datetime
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for unit in units:
        for topic in unit["topics"]:
            entries.append(
                _topic_entry(unit, topic, context, len(entries), now)
            )
    return entries


def topic_payload(subject_id: str, topic_id: str) -> dict[str, Any]:
    _scope(subject_id, topic_id)
    units = syllabus_model.load_units(subject_id)
    entries = _topic_entries(units, _context(subject_id), datetime.now(timezone.utc))
    for entry in entries:
        if entry["topicId"] == topic_id:
            return entry
    raise NotFound("That topic is not part of this subject's syllabus.")


def _unit_payloads(
    units: list[dict[str, Any]],
    entries: list[dict[str, Any]],
    context: dict[str, Any],
) -> list[dict[str, Any]]:
    payloads: list[dict[str, Any]] = []
    for unit in units:
        topics = [entry for entry in entries if entry["unitId"] == unit["id"]]
        total = len(topics)
        completed = sum(1 for topic in topics if topic["status"] == "completed")
        payloads.append(
            {
                "unitId": unit["id"],
                "unitNumber": unit["unitNumber"],
                "unitTitle": unit["unitTitle"],
                "topics": total,
                "completed": completed,
                "inProgress": sum(
                    1 for topic in topics if topic["status"] == "in_progress"
                ),
                "notStarted": sum(
                    1 for topic in topics if topic["status"] == "not_started"
                ),
                "needsRevision": sum(
                    1 for topic in topics if topic["status"] == "needs_revision"
                ),
                "weak": sum(1 for topic in topics if topic["weak"]["isWeak"]),
                "coverage": round(100 * completed / total) if total else 0,
                "hasMaterial": unit["id"] in context["materials"],
            }
        )
    return payloads


def _study_totals(context: dict[str, Any]) -> dict[str, Any]:
    totals = context["activities"].values()
    stamps = [row["last_at"] for row in totals if row.get("last_at")]
    return {
        "sessions": sum(int(row["sessions"] or 0) for row in totals),
        "minutes": sum(int(row["minutes"] or 0) for row in totals),
        "revisionSessions": sum(int(row["revision_sessions"] or 0) for row in totals),
        "lastStudiedAt": max(stamps) if stamps else None,
        "materials": context["materialCount"],
        "savedAnswers": sum(context["saved"].values()),
    }


def _practice_total(context: dict[str, Any]) -> dict[str, Any]:
    stats = _practice_stats(context["practiceRows"])
    stats["submittedSessions"] = context["sessions"]
    return stats


def subject_payload(subject_id: str) -> dict[str, Any]:
    subject = _require_subject(subject_id)
    now = datetime.now(timezone.utc)
    units = syllabus_model.load_units(subject_id)
    context = _context(subject_id)
    entries = _topic_entries(units, context, now)
    total = len(entries)
    completed = sum(1 for entry in entries if entry["status"] == "completed")
    weak = [entry for entry in entries if entry["weak"]["isWeak"]]
    practice = _practice_total(context)
    study = _study_totals(context)
    return {
        "subjectId": subject["id"],
        "subjectName": subject["name"],
        "subjectCode": subject["code"],
        "examDate": subject["exam_date"],
        "daysRemaining": days_remaining(subject["exam_date"]),
        "summary": {
            "topics": total,
            "completed": completed,
            "inProgress": sum(
                1 for entry in entries if entry["status"] == "in_progress"
            ),
            "notStarted": sum(
                1 for entry in entries if entry["status"] == "not_started"
            ),
            "needsRevision": sum(
                1 for entry in entries if entry["status"] == "needs_revision"
            ),
            "weak": len(weak),
            "coverage": round(100 * completed / total) if total else 0,
        },
        "units": _unit_payloads(units, entries, context),
        "topics": entries,
        "weakTopics": weak,
        "practice": practice,
        "study": study,
        "activities": [
            activity_payload(row)
            for row in progress_model.list_activities(subject_id, limit=12)
        ],
        "notice": (
            "Coverage counts the syllabus topics you marked completed. Mastery is "
            "reported separately and only when scored multiple-choice evidence "
            "exists; a written answer is never marked automatically."
        ),
        "generatedAt": now.isoformat(timespec="seconds"),
    }


def overview(user_id: str | None = None) -> dict[str, Any]:
    subjects = subject_model.list_subjects(user_id)
    rows: list[dict[str, Any]] = []
    totals = {
        "subjects": 0,
        "topics": 0,
        "completed": 0,
        "mcqScorable": 0,
        "mcqCorrect": 0,
        "studyMinutes": 0,
        "weak": 0,
    }
    for subject in subjects:
        payload = subject_payload(subject["id"])
        summary = payload["summary"]
        totals["subjects"] += 1
        totals["topics"] += summary["topics"]
        totals["completed"] += summary["completed"]
        totals["mcqScorable"] += payload["practice"]["mcqScorable"]
        totals["mcqCorrect"] += payload["practice"]["mcqCorrect"]
        totals["studyMinutes"] += payload["study"]["minutes"]
        totals["weak"] += summary["weak"]
        rows.append(
            {
                "subjectId": payload["subjectId"],
                "subjectName": payload["subjectName"],
                "subjectCode": payload["subjectCode"],
                "examDate": payload["examDate"],
                "daysRemaining": payload["daysRemaining"],
                "coverage": summary["coverage"],
                "topics": summary["topics"],
                "completed": summary["completed"],
                "weak": summary["weak"],
                "accuracy": payload["practice"]["accuracy"],
                "studyMinutes": payload["study"]["minutes"],
            }
        )
    overall = {
        **totals,
        "coverage": (
            round(100 * totals["completed"] / totals["topics"])
            if totals["topics"]
            else 0
        ),
        "accuracy": (
            round(totals["mcqCorrect"] / totals["mcqScorable"], 4)
            if totals["mcqScorable"]
            else None
        ),
    }
    return {
        "subjects": rows,
        "overall": overall,
        "notice": (
            "Only server-backed subjects are measured here. Progress never counts "
            "a topic as mastered without scored practice evidence."
        ),
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def weak_topics(subject_id: str) -> dict[str, Any]:
    payload = subject_payload(subject_id)
    return {
        "subjectId": payload["subjectId"],
        "subjectName": payload["subjectName"],
        "weakTopics": payload["weakTopics"],
        "total": len(payload["weakTopics"]),
        "notice": (
            "Each weak topic lists the evidence behind it. Correct the evidence — "
            "practise, revise or complete the topic — and the list updates."
        ),
    }


def pyq_frequency(subject_id: str) -> dict[str, Any]:
    counts = progress_model.pyq_topic_counts(subject_id)
    questions = progress_model.pyq_question_count(subject_id)
    return {
        "available": questions > 0,
        "questions": questions,
        "topics": len(counts),
        "counts": counts,
    }


# --------------------------------------------------------------------------- #
# Writes
# --------------------------------------------------------------------------- #

def set_topic_status(subject_id: str, topic_id: str, status: str) -> dict[str, Any]:
    value = str(status or "").strip().lower()
    if value not in PROGRESS_STATUSES:
        raise ValidationError(
            "The topic state must be not_started, in_progress, completed or "
            "needs_revision."
        )
    scope = _scope(subject_id, topic_id)
    progress_model.set_status(subject_id, scope["unit_id"], topic_id, value)
    return topic_payload(subject_id, topic_id)


def _minutes(value: object) -> int:
    if isinstance(value, bool):
        raise ValidationError("Study minutes must be a whole number.")
    try:
        minutes = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise ValidationError(
            "Study minutes must be a whole number, for example 30."
        ) from None
    if not MIN_ACTIVITY_MINUTES <= minutes <= MAX_ACTIVITY_MINUTES:
        raise ValidationError(
            f"Study minutes must be between {MIN_ACTIVITY_MINUTES} and "
            f"{MAX_ACTIVITY_MINUTES}."
        )
    return minutes


def log_activity(
    subject_id: str,
    topic_id: str,
    *,
    kind: object,
    minutes: object,
    note: object = "",
    duplicate_key: object = "",
) -> dict[str, Any]:
    value = str(kind or "").strip().lower()
    if value not in ACTIVITY_KINDS:
        raise ValidationError(
            "The activity must be one of: " + ", ".join(ACTIVITY_KINDS) + "."
        )
    scope = _scope(subject_id, topic_id)
    key = str(duplicate_key or "").strip()
    if key and not DUPLICATE_KEY_RE.fullmatch(key):
        raise ValidationError(
            "The activity identifier may only use letters, numbers and - _ . :"
        )
    row, duplicate = progress_model.log_activity(
        subject_id=subject_id,
        unit_id=scope["unit_id"],
        topic_id=topic_id,
        kind=value,
        minutes=_minutes(minutes),
        note=" ".join(str(note or "").split())[:MAX_NOTE_CHARS],
        duplicate_key=key,
    )
    if row is None:
        raise ValidationError("The study activity could not be saved. Try again.")
    return {
        "activity": activity_payload(row),
        "duplicate": duplicate,
        "progress": topic_payload(subject_id, topic_id),
        "notice": (
            "This activity was already recorded, so it was not counted twice."
            if duplicate
            else ""
        ),
    }


def reset_progress(user_id: str | None = None) -> dict[str, Any]:
    """Reset every learner-generated progress record across all subjects.

    Syllabus, uploaded materials, PYQs, the question bank, practice sets,
    saved answers, generated content, conversations and configuration are
    never touched. The reset runs in one transaction; any failure rolls back.
    """
    stamp = now_iso()
    subject_filter = ""
    params_subjects: tuple = ()
    if user_id:
        subject_filter = " AND subject_id IN (SELECT id FROM subjects WHERE user_id = ?)"
        params_subjects = (user_id,)

    with transaction() as connection:
        # 1. Syllabus completion state -> not-started (the authority).
        topics_reset = connection.execute(
            "UPDATE topics SET status = 'not-started' WHERE unit_id IN ("
            "SELECT id FROM units WHERE subject_id IN ("
            "SELECT id FROM subjects" + (" WHERE user_id = ?" if user_id else "") + "))",
            params_subjects,
        ).rowcount

        # 2. Progress overlays (needs_revision, last_studied_at).
        progress_deleted = connection.execute(
            "DELETE FROM topic_progress WHERE 1=1" + (" AND subject_id IN (SELECT id FROM subjects WHERE user_id = ?)" if user_id else ""),
            params_subjects,
        ).rowcount

        # 3. Logged study time and activity history.
        activities_deleted = connection.execute(
            "DELETE FROM study_activities WHERE 1=1" + (" AND subject_id IN (SELECT id FROM subjects WHERE user_id = ?)" if user_id else ""),
            params_subjects,
        ).rowcount

        # 4. Practice attempt history, answers and results.
        sessions_deleted = connection.execute(
            "DELETE FROM practice_sessions WHERE 1=1" + (" AND subject_id IN (SELECT id FROM subjects WHERE user_id = ?)" if user_id else ""),
            params_subjects,
        ).rowcount

        # 5. Exam Rescue learner completion state.
        tasks_reset = connection.execute(
            "UPDATE exam_plan_tasks SET status = 'pending', completed_at = NULL, "
            "updated_at = ? WHERE plan_id IN (SELECT id FROM exam_plans WHERE 1=1"
            + (" AND subject_id IN (SELECT id FROM subjects WHERE user_id = ?)" if user_id else "") + ")",
            (stamp, *params_subjects),
        ).rowcount

        # Keep stored syllabus-coverage snapshots.
        plan_rows = connection.execute(
            "SELECT id, summary FROM exam_plans WHERE 1=1"
            + (" AND subject_id IN (SELECT id FROM subjects WHERE user_id = ?)" if user_id else ""),
            params_subjects,
        ).fetchall()
        for plan in plan_rows:
            try:
                summary = json.loads(plan["summary"] or "{}")
            except (TypeError, ValueError):
                summary = {}
            if not isinstance(summary, dict):
                summary = {}
            summary["completedTopics"] = 0
            summary["coverage"] = 0
            connection.execute(
                "UPDATE exam_plans SET summary = ?, updated_at = ? WHERE id = ?",
                (json.dumps(summary), stamp, plan["id"]),
            )

        connection.execute(
            "UPDATE exam_plans SET updated_at = ? WHERE 1=1"
            + (" AND subject_id IN (SELECT id FROM subjects WHERE user_id = ?)" if user_id else ""),
            (stamp, *params_subjects),
        )

    return {
        "ok": True,
        "reset": {
            "topicsReset": int(topics_reset or 0),
            "progressOverlaysCleared": int(progress_deleted or 0),
            "studyActivitiesDeleted": int(activities_deleted or 0),
            "practiceSessionsDeleted": int(sessions_deleted or 0),
            "examTasksReset": int(tasks_reset or 0),
            "examPlansUpdated": len(plan_rows),
        },
        "message": (
            "Learning progress has been reset. Your subjects, syllabus, "
            "materials, PYQs, question bank, practice sets, saved answers, "
            "generated content and conversations were not changed."
        ),
    }
