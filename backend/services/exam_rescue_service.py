"""Exam Rescue: an adaptive preparation plan built from real evidence.

Priorities use three transparent components and nothing else:

* syllabus state (not started / in progress / needs revision / completed),
* multiple-choice practice performance from submitted practice sessions,
* how often the topic appears in the student's uploaded previous year papers.

If no PYQ record is mapped, that component is removed and the plan says so. No
examination prediction, question frequency or difficulty is invented.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any

from errors import NotFound, ValidationError
from models import exam_plan as exam_plan_model
from models import subject as subject_model
from models.subject import now_iso
from services import progress_service

INTENSITIES = ("focus", "balanced", "steady")
INTENSITY_FACTOR = {"focus": 1.2, "balanced": 1.0, "steady": 0.8}
PLAN_STATUSES = exam_plan_model.PLAN_STATUSES
TASK_STATUSES = exam_plan_model.TASK_STATUSES

MIN_DAILY_MINUTES = 15
MAX_DAILY_MINUTES = 720
MAX_HORIZON_DAYS = 400

BASE_BY_STATUS = {
    "not_started": 40.0,
    "in_progress": 30.0,
    "needs_revision": 55.0,
    "completed": 12.0,
}
UNPRACTISED_BONUS = 10.0
MAX_PRACTICE_WEIGHT = 25.0
MAX_PYQ_WEIGHT = 30.0
HIGH_BAND = 45.0
MEDIUM_BAND = 25.0
BASE_MINUTES = {"high": 55, "medium": 40, "low": 25}
MIN_TASK_MINUTES = 15
MAX_TASK_MINUTES = 120


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _exam_date(value: object) -> date:
    try:
        parsed = date.fromisoformat(str(value or "").strip())
    except ValueError:
        raise ValidationError(
            "Enter the examination date as YYYY-MM-DD."
        ) from None
    remaining = (parsed - _today()).days
    if remaining < 0:
        raise ValidationError(
            "That examination date has already passed. Choose today or a later date."
        )
    if remaining > MAX_HORIZON_DAYS:
        raise ValidationError(
            f"A preparation plan can cover at most {MAX_HORIZON_DAYS} days."
        )
    return parsed


def _daily_minutes(value: object) -> int:
    if isinstance(value, bool):
        raise ValidationError("Daily study minutes must be a whole number.")
    try:
        minutes = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise ValidationError(
            "Daily study minutes must be a whole number, for example 90."
        ) from None
    if not MIN_DAILY_MINUTES <= minutes <= MAX_DAILY_MINUTES:
        raise ValidationError(
            f"Daily study minutes must be between {MIN_DAILY_MINUTES} and "
            f"{MAX_DAILY_MINUTES}."
        )
    return minutes


def _intensity(value: object) -> str:
    level = str(value or "").strip().lower() or "balanced"
    if level not in INTENSITIES:
        raise ValidationError(
            "Preparation intensity must be focus, balanced or steady."
        )
    return level


def _require_plan(plan_id: str, user_id: str | None = None) -> dict[str, Any]:
    row = exam_plan_model.get_plan(plan_id)
    if not row:
        raise NotFound("That exam plan no longer exists. Refresh the list.")
    if user_id:
        subject = subject_model.get_subject_for_user(row["subject_id"], user_id)
        if not subject:
            raise NotFound("That exam plan no longer exists. Refresh the list.")
    return row


def _json_dict(raw: object) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(str(raw or "{}"))
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


# --------------------------------------------------------------------------- #
# Topic prioritisation
# --------------------------------------------------------------------------- #

def _band(score: float) -> str:
    if score >= HIGH_BAND:
        return "high"
    if score >= MEDIUM_BAND:
        return "medium"
    return "low"


def _activity(topic: dict[str, Any]) -> str:
    status = topic["status"]
    if status == "needs_revision":
        return "Review weak topics"
    if topic["weak"]["isWeak"] and topic["practice"]["mcqScorable"] > 0:
        return "Review weak topics"
    if status == "not_started":
        return "Read uploaded material" if topic["study"]["hasMaterial"] else "Study a concept"
    if status == "in_progress":
        if topic["practice"]["attempts"] == 0 and topic["study"]["hasMaterial"]:
            return "Read uploaded material"
        return "Practice questions"
    if topic["weak"]["isWeak"]:
        return "Review weak topics"
    if topic["study"]["savedAnswers"]:
        return "Revise an existing answer"
    return "Practice questions"


def _reason(topic: dict[str, Any], pyq: dict[str, Any]) -> str:
    parts = [topic["statusLabel"]]
    practice = topic["practice"]
    if practice["mcqScorable"]:
        parts.append(
            f"{round(practice['accuracy'] * 100)}% MCQ accuracy from "
            f"{practice['mcqScorable']} scored attempt(s)"
        )
    elif practice["attempts"]:
        parts.append(
            f"{practice['attempts']} practice answer(s), none auto-scored"
        )
    else:
        parts.append("No practice evidence yet")
    if pyq["available"]:
        count = pyq["counts"].get(topic["topicId"], 0)
        parts.append(
            f"{count} previous year question(s)" if count else "No PYQ appearance"
        )
    mastery = topic["mastery"]
    if mastery["score"] is None:
        parts.append("Mastery not measurable yet")
    else:
        parts.append(
            f"Mastery {mastery['score']}% ({mastery['confidence']} confidence)"
        )
    return " · ".join(parts)


def _priorities(
    payload: dict[str, Any], pyq: dict[str, Any]
) -> list[dict[str, Any]]:
    counts = pyq["counts"]
    maximum = max(counts.values()) if counts else 0
    rows: list[dict[str, Any]] = []
    for topic in payload["topics"]:
        base = BASE_BY_STATUS[topic["status"]]
        practice = topic["practice"]
        if practice["mcqScorable"]:
            practice_component = MAX_PRACTICE_WEIGHT * (
                1 - float(practice["accuracy"] or 0)
            )
        elif topic["status"] != "completed":
            practice_component = UNPRACTISED_BONUS
        else:
            practice_component = 0.0
        pyq_component = 0.0
        if pyq["available"] and maximum:
            pyq_component = MAX_PYQ_WEIGHT * (
                counts.get(topic["topicId"], 0) / maximum
            )
        score = round(
            min(100.0, base + practice_component + pyq_component), 1
        )
        rows.append(
            {
                "topicId": topic["topicId"],
                "topicTitle": topic["topicName"],
                "unitId": topic["unitId"],
                "unitTitle": topic["unitTitle"],
                "priorityScore": score,
                "priorityBand": _band(score),
                "reason": _reason(topic, pyq),
                "activity": _activity(topic),
                "source": topic,
            }
        )
    rows.sort(
        key=lambda row: (
            -row["priorityScore"],
            row["unitTitle"],
            row["topicTitle"],
        )
    )
    return rows


# --------------------------------------------------------------------------- #
# Scheduling
# --------------------------------------------------------------------------- #

def _task_minutes(band: str, intensity: str) -> int:
    scaled = BASE_MINUTES[band] * INTENSITY_FACTOR[intensity]
    minutes = int(round(scaled / 5.0) * 5)
    return max(MIN_TASK_MINUTES, min(MAX_TASK_MINUTES, minutes))


def _schedule(
    priorities: list[dict[str, Any]], days: int, daily_minutes: int, intensity: str
) -> tuple[list[dict[str, Any]], int]:
    """Fill each day up to the student's own limit; never over-allocate."""
    tasks: list[dict[str, Any]] = []
    day = 1
    used = 0
    unscheduled = 0
    for row in priorities:
        minutes = _task_minutes(row["priorityBand"], intensity)
        if used and used + minutes > daily_minutes:
            if day >= days:
                unscheduled += 1
                continue
            day += 1
            used = 0
        minutes = min(minutes, daily_minutes)
        if used + minutes > daily_minutes:
            unscheduled += 1
            continue
        tasks.append({**row, "day": day, "minutes": minutes})
        used += minutes
    return tasks, unscheduled


def _summary(
    payload: dict[str, Any],
    pyq: dict[str, Any],
    scheduled: list[dict[str, Any]],
    unscheduled: int,
    days: int,
    daily_minutes: int,
) -> dict[str, Any]:
    summary = payload["summary"]
    return {
        "examDays": days,
        "dailyMinutes": daily_minutes,
        "totalTopics": summary["topics"],
        "completedTopics": summary["completed"],
        "remainingTopics": summary["topics"] - summary["completed"],
        "scheduledTopics": len(scheduled),
        "unscheduledTopics": unscheduled,
        "plannedMinutes": sum(task["minutes"] for task in scheduled),
        "availableMinutes": days * daily_minutes,
        "coverage": summary["coverage"],
        "pyqAvailable": pyq["available"],
        "pyqQuestions": pyq["questions"],
        "pyqTopics": pyq["topics"],
        "practiceSessions": payload["practice"]["submittedSessions"],
        "materials": payload["study"]["materials"],
        "savedAnswers": payload["study"]["savedAnswers"],
    }


def _explanation(
    days: int,
    scheduled: list[dict[str, Any]],
    unscheduled: int,
    completed: int = 0,
    moved: int = 0,
) -> str:
    parts = [f"{days} study day(s) before the examination."]
    if completed:
        parts.append(f"{completed} completed session(s) were kept.")
    parts.append(f"{len(scheduled)} topic session(s) scheduled.")
    if moved:
        parts.append(f"{moved} high-priority topic(s) moved earlier.")
    if unscheduled:
        parts.append(
            f"{unscheduled} topic(s) no longer fit in the remaining study time."
        )
    return " ".join(parts)


# --------------------------------------------------------------------------- #
# Payloads
# --------------------------------------------------------------------------- #

def _task_payload(task: dict[str, Any], start: date) -> dict[str, Any]:
    day = int(task["day"])
    return {
        "id": task["id"],
        "day": day,
        "date": (start + timedelta(days=day - 1)).isoformat(),
        "unitId": task["unit_id"],
        "topicId": task["topic_id"],
        "unitTitle": task["unit_title"],
        "topicTitle": task["topic_title"],
        "priorityScore": round(float(task["priority_score"]), 1),
        "priorityBand": task["priority_band"],
        "minutes": task["minutes"],
        "activity": task["activity"],
        "reason": task["reason"],
        "status": task["status"],
        "completedAt": task["completed_at"],
    }


def _revision_payload(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "sequence": row["sequence"],
        "reason": row["reason"],
        "detail": _json_dict(row["detail"]),
        "createdAt": row["created_at"],
    }


def _missed_sessions(plan: dict[str, Any], tasks: list[dict[str, Any]]) -> int:
    start = progress_service._date_from(plan["created_at"])
    if start is None:
        return 0
    today = _today()
    return sum(
        1
        for task in tasks
        if task["status"] == "pending"
        and start + timedelta(days=int(task["day"]) - 1) < today
    )


def plan_payload(
    plan: dict[str, Any], *, explanation: str | None = None
) -> dict[str, Any]:
    subject = subject_model.get_subject(plan["subject_id"])
    summary = _json_dict(plan["summary"])
    stored = exam_plan_model.tasks(plan["id"])
    revisions = [_revision_payload(row) for row in exam_plan_model.revisions(plan["id"])]
    start = progress_service._date_from(plan["created_at"]) or _today()
    tasks = [_task_payload(task, start) for task in stored]
    completed = sum(1 for task in tasks if task["status"] == "completed")
    pending = sum(1 for task in tasks if task["status"] == "pending")
    skipped = sum(1 for task in tasks if task["status"] == "skipped")
    remaining_days = progress_service.days_remaining(plan["exam_date"])
    pyq_available = bool(summary.get("pyqAvailable"))
    return {
        "id": plan["id"],
        "subjectId": plan["subject_id"],
        "subjectName": subject["name"] if subject else "",
        "examDate": plan["exam_date"],
        "daysRemaining": remaining_days,
        "dailyMinutes": plan["daily_minutes"],
        "intensity": plan["intensity"],
        "status": plan["status"],
        "summary": {
            **summary,
            "planCompletion": (
                round(100 * completed / len(tasks)) if tasks else 0
            ),
            "completedTasks": completed,
            "pendingTasks": pending,
            "skippedTasks": skipped,
            "missedSessions": _missed_sessions(plan, stored),
            "remainingMinutes": sum(
                task["minutes"] for task in tasks if task["status"] == "pending"
            ),
        },
        "evidence": {
            "pyqAvailable": pyq_available,
            "pyqQuestions": int(summary.get("pyqQuestions") or 0),
            "pyqTopics": int(summary.get("pyqTopics") or 0),
            "practiceSessions": int(summary.get("practiceSessions") or 0),
            "materials": int(summary.get("materials") or 0),
            "savedAnswers": int(summary.get("savedAnswers") or 0),
        },
        "tasks": tasks,
        "revisions": revisions,
        "lastRevision": revisions[-1] if revisions else None,
        "explanation": explanation or (revisions[-1]["reason"] if revisions else ""),
        "notice": (
            "PYQ evidence is unavailable for this subject, so priorities use only "
            "syllabus state and your practice results."
            if not pyq_available
            else "PYQ frequency comes from your uploaded previous year papers. It "
            "is historical evidence, never a prediction of the next examination."
        ),
        "createdAt": plan["created_at"],
        "updatedAt": plan["updated_at"],
    }


def plan_list_payload(plan: dict[str, Any]) -> dict[str, Any]:
    summary = _json_dict(plan["summary"])
    subject = subject_model.get_subject(plan["subject_id"])
    return {
        "id": plan["id"],
        "subjectId": plan["subject_id"],
        "subjectName": subject["name"] if subject else "",
        "examDate": plan["exam_date"],
        "daysRemaining": progress_service.days_remaining(plan["exam_date"]),
        "dailyMinutes": plan["daily_minutes"],
        "intensity": plan["intensity"],
        "status": plan["status"],
        "totalTopics": int(summary.get("totalTopics") or 0),
        "completedTopics": int(summary.get("completedTopics") or 0),
        "scheduledTopics": int(summary.get("scheduledTopics") or 0),
        "plannedMinutes": int(summary.get("plannedMinutes") or 0),
        "coverage": int(summary.get("coverage") or 0),
        "pyqAvailable": bool(summary.get("pyqAvailable")),
        "createdAt": plan["created_at"],
        "updatedAt": plan["updated_at"],
    }


# --------------------------------------------------------------------------- #
# Writes
# --------------------------------------------------------------------------- #

def create_plan(
    subject_id: str, *, exam_date: object, daily_minutes: object, intensity: object
) -> dict[str, Any]:
    payload = progress_service.subject_payload(subject_id)
    exam = _exam_date(exam_date)
    minutes = _daily_minutes(daily_minutes)
    level = _intensity(intensity)
    days = max(1, (exam - _today()).days)
    pyq = progress_service.pyq_frequency(subject_id)
    priorities = _priorities(payload, pyq)
    if not priorities:
        raise ValidationError(
            "This subject's syllabus has no topics to plan. Check the extracted "
            "syllabus first."
        )
    scheduled, unscheduled = _schedule(priorities, days, minutes, level)
    if not scheduled:
        raise ValidationError(
            "No study session fit into the available time. Raise the daily study "
            "minutes or choose a later examination date."
        )
    summary = _summary(payload, pyq, scheduled, unscheduled, days, minutes)
    detail = {
        "days": days,
        "dailyMinutes": minutes,
        "intensity": level,
        "evidence": {
            "pyqAvailable": pyq["available"],
            "pyqQuestions": pyq["questions"],
            "practiceSessions": payload["practice"]["submittedSessions"],
            "materials": payload["study"]["materials"],
            "savedAnswers": payload["study"]["savedAnswers"],
        },
    }
    row = exam_plan_model.create_plan(
        subject_id=subject_id,
        exam_date=exam.isoformat(),
        daily_minutes=minutes,
        intensity=level,
        summary=summary,
        tasks=scheduled,
        reason="Plan created",
        detail=detail,
    )
    return plan_payload(
        row, explanation=_explanation(days, scheduled, unscheduled)
    )


def list_plans(subject_id: str = "", user_id: str | None = None) -> dict[str, Any]:
    if subject_id:
        subject = subject_model.get_subject_for_user(subject_id, user_id) if user_id else subject_model.get_subject(subject_id)
        if not subject:
            raise NotFound("That subject no longer exists. Refresh the page.")
    rows = exam_plan_model.list_plans(subject_id)
    if user_id:
        # Filter plans whose subject belongs to the user.
        owned = [r for r in rows if subject_model.get_subject_for_user(r["subject_id"], user_id)]
        rows = owned
    return {"plans": [plan_list_payload(row) for row in rows]}


def get_plan(plan_id: str, user_id: str | None = None) -> dict[str, Any]:
    return plan_payload(_require_plan(plan_id, user_id))


def replan(plan_id: str, *, reason: str = "Replanned", user_id: str | None = None) -> dict[str, Any]:
    plan = _require_plan(plan_id, user_id)
    if plan["status"] != "active":
        raise ValidationError("Reactivate this plan before replanning it.")
    exam = progress_service._date_from(plan["exam_date"])
    if exam is None:
        raise ValidationError("This plan has no readable examination date.")
    days = (exam - _today()).days
    if days < 0:
        raise ValidationError(
            "The examination date of this plan has passed. Change the date first."
        )
    horizon = max(1, days)
    payload = progress_service.subject_payload(plan["subject_id"])
    pyq = progress_service.pyq_frequency(plan["subject_id"])
    completed_rows = exam_plan_model.completed_tasks(plan_id)
    completed_topics = {
        row["topic_id"] for row in completed_rows if row["topic_id"]
    }
    old_pending = exam_plan_model.pending_tasks(plan_id)
    old_days = {
        row["topic_id"]: int(row["day"]) for row in old_pending if row["topic_id"]
    }
    priorities = [
        row
        for row in _priorities(payload, pyq)
        if row["topicId"] not in completed_topics
    ]
    scheduled, unscheduled = _schedule(
        priorities, horizon, int(plan["daily_minutes"]), plan["intensity"]
    )
    moved = sum(
        1
        for task in scheduled
        if task["priorityBand"] == "high"
        and task["topicId"] in old_days
        and task["day"] < old_days[task["topicId"]]
    )
    summary = _summary(
        payload,
        pyq,
        scheduled,
        unscheduled,
        horizon,
        int(plan["daily_minutes"]),
    )
    detail = {
        "daysRemaining": horizon,
        "completedSessions": len(completed_rows),
        "scheduledTopics": len(scheduled),
        "unscheduledTopics": unscheduled,
        "movedEarlier": moved,
    }
    updated = exam_plan_model.replace_pending_tasks(
        plan_id,
        summary=summary,
        tasks=scheduled,
        reason=reason,
        detail=detail,
    )
    if updated is None:
        raise NotFound("That exam plan no longer exists. Refresh the list.")
    return plan_payload(
        updated,
        explanation=_explanation(
            horizon, scheduled, unscheduled, len(completed_rows), moved
        ),
    )


def update_plan(plan_id: str, body: dict[str, Any], user_id: str | None = None) -> dict[str, Any]:
    plan = _require_plan(plan_id, user_id)
    fields: dict[str, Any] = {}
    changed = False

    if "examDate" in body:
        exam = _exam_date(body.get("examDate"))
        fields["exam_date"] = exam.isoformat()
        changed = True
    if "dailyMinutes" in body:
        fields["daily_minutes"] = _daily_minutes(body.get("dailyMinutes"))
        changed = True
    if "intensity" in body:
        fields["intensity"] = _intensity(body.get("intensity"))
        changed = True

    if "status" in body:
        status = str(body.get("status") or "").strip().lower()
        if status not in PLAN_STATUSES:
            raise ValidationError("The plan status must be active or archived.")
        fields["status"] = status
        changed = True

    if not changed:
        raise ValidationError(
            "Send a new date, daily minutes, intensity or status to update the plan."
        )

    status_only = set(fields) == {"status"}
    exam_plan_model.update_plan(plan_id, **fields)
    if status_only:
        return plan_payload(_require_plan(plan_id))

    if fields.get("status") == "archived":
        return plan_payload(_require_plan(plan_id))
    return replan(plan_id, reason="Plan settings changed")


def update_task(plan_id: str, task_id: str, status: object, user_id: str | None = None) -> dict[str, Any]:
    value = str(status or "").strip().lower()
    if value not in TASK_STATUSES:
        raise ValidationError(
            "The session status must be pending, completed or skipped."
        )
    plan = _require_plan(plan_id, user_id)
    if plan["status"] != "active":
        raise ValidationError(
            "Reactivate this plan before changing its study sessions."
        )
    task = exam_plan_model.task_row(plan_id, task_id)
    if not task:
        raise NotFound("That study session is not part of this plan.")
    if task["status"] != value:
        timestamp = now_iso()
        if value == "completed":
            exam_plan_model.complete_task(plan_id, task_id, timestamp)
        else:
            exam_plan_model.set_task_status(
                plan_id, task_id, value, timestamp=timestamp
            )
        exam_plan_model.update_plan(plan_id)
    return plan_payload(_require_plan(plan_id))


def delete_plan(plan_id: str, user_id: str | None = None) -> dict[str, Any]:
    plan = _require_plan(plan_id, user_id)
    row = exam_plan_model.delete_plan(plan_id)
    if not row:
        raise NotFound("That exam plan no longer exists. Refresh the list.")
    return {
        "ok": True,
        "id": plan_id,
        "subjectId": row["subject_id"],
        "tasks": row["tasks"],
        "revisions": row["revisions"],
        "message": (
            "The preparation plan, its scheduled sessions and its revision history "
            "were deleted. Study time that was already logged stays in progress."
        ),
    }
