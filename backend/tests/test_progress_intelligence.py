"""Phase 4.4 progress intelligence and exam rescue tests.

The tests use their own temporary database and upload folders and never touch
the project data. Progress is exercised through the real syllabus, practice and
PYQ tables; no AI provider call is made. Run from the backend directory:

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import os
import tempfile
import unittest
import uuid
from datetime import datetime, timedelta, timezone

_TEST_ROOT = tempfile.mkdtemp(prefix="semaura-progress-tests-")

os.environ["DATABASE_PATH"] = os.path.join(_TEST_ROOT, "progress-test.db")
os.environ["UPLOAD_DIR"] = os.path.join(_TEST_ROOT, "uploads")
os.environ["MATERIAL_DIR"] = os.path.join(_TEST_ROOT, "materials")
os.environ["PYQ_DIR"] = os.path.join(_TEST_ROOT, "pyq")
# This module is imported before the other suites, and configuration is read
# once per process: keep the small upload limits the suite relies on.
os.environ["MAX_MATERIAL_MB"] = "1"
os.environ["MAX_PYQ_MB"] = "1"
os.environ.setdefault("LLM_API_KEY", "test-key")

from app import create_app  # noqa: E402
from auth_helpers import register_and_login  # noqa: E402
from database.db import execute, query_one  # noqa: E402
from models import pyq as pyq_model  # noqa: E402
from models import subject as subject_model  # noqa: E402
from models import syllabus as syllabus_model  # noqa: E402

_TEST_USER_ID = None

SYLLABUS_UNITS = [
    {
        "unit_number": 1,
        "unit_title": "Process management",
        "topics": [
            {"name": "Scheduling", "subtopics": ["Round robin", "Priority"]},
            {"name": "Deadlocks", "subtopics": ["Necessary conditions"]},
        ],
    },
    {
        "unit_number": 2,
        "unit_title": "Memory management",
        "topics": [
            {"name": "Paging", "subtopics": []},
            {"name": "Virtual memory", "subtopics": []},
        ],
    },
]

DATABASE_UNITS = [
    {
        "unit_number": 1,
        "unit_title": "Relational design",
        "topics": [{"name": "Normalization", "subtopics": ["Functional dependencies"]}],
    }
]


def today() -> "datetime.date":
    return datetime.now(timezone.utc).date()


def iso_days(offset: int) -> str:
    return (today() + timedelta(days=offset)).isoformat()


def make_subject(
    name: str, units=SYLLABUS_UNITS, *, with_syllabus: bool = True
) -> dict:
    subject = subject_model.create_subject(name=name, code="CS 402", semester="Semester V", user_id=_TEST_USER_ID)
    if not with_syllabus:
        return subject
    document = syllabus_model.create_document(
        subject_id=subject["id"],
        filename=f"{subject['id']}.pdf",
        stored_name=f"{subject['id']}.pdf",
        size=2048,
        sha256=f"sha-{subject['id']}",
    )
    syllabus_model.replace_units(subject["id"], document["id"], units)
    return subject


class ProgressIntelligenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = create_app()
        cls.app.testing = True
        cls.client = cls.app.test_client()
        cls.test_email = "progress@example.com"
        cls.test_password = "Passw0rd!"
        cls.user_id = register_and_login(cls.client, email=cls.test_email, password=cls.test_password)
        global _TEST_USER_ID
        _TEST_USER_ID = cls.user_id

    def setUp(self) -> None:
        self.created: list[str] = []

    def tearDown(self) -> None:
        for subject_id in self.created:
            self.client.delete(f"/api/subjects/{subject_id}")

    # -------------------------------------------------------------- helpers

    def fresh(self, name: str = "Operating Systems", units=SYLLABUS_UNITS):
        subject = make_subject(name, units)
        self.created.append(subject["id"])
        return subject, syllabus_model.load_units(subject["id"])

    def progress(self, subject_id: str) -> dict:
        response = self.client.get(f"/api/progress/subjects/{subject_id}")
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()

    def topic(self, subject_id: str, topic_id: str) -> dict:
        response = self.client.get(
            f"/api/progress/topics/{topic_id}?subjectId={subject_id}"
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()

    def create_mcq(self, subject, unit, topic, *, correct="A", marks=2) -> dict:
        response = self.client.post(
            "/api/questions",
            json={
                "subjectId": subject["id"],
                "unitId": unit["id"],
                "topicId": topic["id"],
                "text": (
                    f"Practice {uuid.uuid4().hex[:10]} on {topic['name']}: choose the "
                    "answer that matches the syllabus definition."
                ),
                "marks": marks,
                "difficulty": "easy",
                "questionType": "multiple_choice",
                "source": "manual",
                "options": [
                    "First explanation",
                    "Second explanation",
                    "Third explanation",
                    "Fourth explanation",
                ],
                "correctOption": correct,
            },
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()

    def create_descriptive(self, subject, unit, topic) -> dict:
        response = self.client.post(
            "/api/questions",
            json={
                "subjectId": subject["id"],
                "unitId": unit["id"],
                "topicId": topic["id"],
                "text": (
                    f"Explain {topic['name']} in detail with one worked example, "
                    f"{uuid.uuid4().hex[:8]}."
                ),
                "marks": 8,
                "difficulty": "medium",
                "questionType": "descriptive",
                "source": "manual",
            },
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()

    def practise(self, subject, question, *, selected="", answer=""):
        created = self.client.post(
            "/api/practice-sets",
            json={
                "subjectId": subject["id"],
                "title": f"Drill {uuid.uuid4().hex[:6]}",
                "questionIds": [question["id"]],
            },
        )
        self.assertEqual(created.status_code, 201, created.get_json())
        set_row = created.get_json()
        started = self.client.post(
            "/api/practice-sessions", json={"setId": set_row["id"]}
        )
        self.assertEqual(started.status_code, 201, started.get_json())
        payload = started.get_json()
        item = payload["questions"][0]
        saved = self.client.post(
            f"/api/practice-sessions/{payload['session']['id']}/answers",
            json={
                "itemId": item["id"],
                "answer": answer,
                "selectedOption": selected,
            },
        )
        self.assertEqual(saved.status_code, 200, saved.get_json())
        submitted = self.client.post(
            f"/api/practice-sessions/{payload['session']['id']}/submit"
        )
        self.assertEqual(submitted.status_code, 200, submitted.get_json())
        return submitted.get_json()

    def add_pyq(self, subject, unit, topic, *, count=2, year=2024) -> dict:
        paper = pyq_model.create_paper(
            subject_id=subject["id"],
            original_name="previous-paper.pdf",
            stored_name=f"paper-{uuid.uuid4().hex}.pdf",
            size=4096,
            sha256=f"sha-{uuid.uuid4().hex}",
            exam_year=year,
            status="ready",
            message="Two questions read.",
            question_count=count,
        )
        pyq_model.create_questions(
            paper["id"],
            subject["id"],
            [
                {
                    "number": str(index + 1),
                    "text": (
                        f"Previous year question {index + 1} about {topic['name']} "
                        "with a written justification."
                    ),
                    "marks": 8,
                    "section": "A",
                    "page": 1,
                    "unit_id": unit["id"],
                    "unit_number": unit["unitNumber"],
                    "unit_title": unit["unitTitle"],
                    "topic_id": topic["id"],
                    "topic_name": topic["name"],
                    "mapping_confidence": 0.9,
                    "needs_review": False,
                    "review_reason": "",
                    "position": index,
                }
                for index in range(count)
            ],
        )
        return paper

    # --------------------------------------------------------------- progress

    def test_subject_progress_reports_unstarted_topics_without_mastery(self):
        subject, units = self.fresh()
        payload = self.progress(subject["id"])

        self.assertEqual(payload["summary"]["topics"], 4)
        self.assertEqual(payload["summary"]["completed"], 0)
        self.assertEqual(payload["summary"]["coverage"], 0)
        self.assertEqual(len(payload["weakTopics"]), 4)
        first = payload["topics"][0]
        self.assertEqual(first["status"], "not_started")
        self.assertIsNone(first["mastery"]["score"])
        self.assertEqual(first["mastery"]["confidence"], "unavailable")
        self.assertIn("insufficient practice data", first["mastery"]["note"].lower())
        self.assertIn("Not started", first["weak"]["reasons"])

    def test_topic_progress_can_be_read_by_id_with_subject_scope(self):
        subject, units = self.fresh()
        topic = units[0]["topics"][0]
        payload = self.topic(subject["id"], topic["id"])
        self.assertEqual(payload["topicName"], "Scheduling")
        self.assertEqual(payload["unitNumber"], 1)
        self.assertEqual(payload["status"], "not_started")

    def test_topic_progress_rejects_a_topic_from_another_subject(self):
        subject, units = self.fresh()
        other, other_units = self.fresh("Database Systems", DATABASE_UNITS)
        response = self.client.get(
            f"/api/progress/topics/{other_units[0]['topics'][0]['id']}"
            f"?subjectId={subject['id']}"
        )
        self.assertEqual(response.status_code, 404, response.get_json())

    def test_marking_a_topic_completed_updates_coverage_and_syllabus(self):
        subject, units = self.fresh()
        topic = units[0]["topics"][0]
        response = self.client.patch(
            f"/api/progress/topics/{topic['id']}",
            json={"subjectId": subject["id"], "status": "completed"},
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        updated = response.get_json()
        self.assertEqual(updated["status"], "completed")

        payload = self.progress(subject["id"])
        self.assertEqual(payload["summary"]["completed"], 1)
        self.assertEqual(payload["summary"]["coverage"], 25)
        stored = query_one("SELECT status FROM topics WHERE id = ?", (topic["id"],))
        self.assertEqual(stored["status"], "completed")

    def test_needs_revision_keeps_the_syllabus_in_learning(self):
        subject, units = self.fresh()
        topic = units[0]["topics"][0]
        response = self.client.patch(
            f"/api/progress/topics/{topic['id']}",
            json={"subjectId": subject["id"], "status": "needs_revision"},
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        payload = response.get_json()
        self.assertEqual(payload["status"], "needs_revision")
        stored = query_one("SELECT status FROM topics WHERE id = ?", (topic["id"],))
        self.assertEqual(stored["status"], "learning")
        self.assertIn("Marked as needing revision", payload["weak"]["reasons"])

    def test_invalid_topic_state_is_rejected(self):
        subject, units = self.fresh()
        topic = units[0]["topics"][0]
        response = self.client.patch(
            f"/api/progress/topics/{topic['id']}",
            json={"subjectId": subject["id"], "status": "mastered"},
        )
        self.assertEqual(response.status_code, 400, response.get_json())
        self.assertIn("not_started", response.get_json()["error"]["message"])

    def test_missing_subject_is_reported_as_not_found(self):
        _, units = self.fresh()
        topic = units[0]["topics"][0]
        response = self.client.patch(
            f"/api/progress/topics/{topic['id']}",
            json={"subjectId": "sub-doesnotexist", "status": "completed"},
        )
        self.assertEqual(response.status_code, 404, response.get_json())

    def test_activity_requires_valid_minutes_and_kind(self):
        subject, units = self.fresh()
        topic = units[0]["topics"][0]
        path = f"/api/progress/topics/{topic['id']}/activities"

        zero = self.client.post(
            path,
            json={"subjectId": subject["id"], "kind": "study", "minutes": 0},
        )
        self.assertEqual(zero.status_code, 400, zero.get_json())

        broken = self.client.post(
            path,
            json={"subjectId": subject["id"], "kind": "study", "minutes": "abc"},
        )
        self.assertEqual(broken.status_code, 400, broken.get_json())

        kind = self.client.post(
            path,
            json={"subjectId": subject["id"], "kind": "scrolling", "minutes": 30},
        )
        self.assertEqual(kind.status_code, 400, kind.get_json())

    def test_logged_activity_adds_study_time_to_progress(self):
        subject, units = self.fresh()
        topic = units[0]["topics"][0]
        response = self.client.post(
            f"/api/progress/topics/{topic['id']}/activities",
            json={
                "subjectId": subject["id"],
                "kind": "study",
                "minutes": 45,
                "note": "Worked through round robin scheduling",
            },
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        payload = response.get_json()
        self.assertFalse(payload["duplicate"])
        self.assertEqual(payload["activity"]["minutes"], 45)
        self.assertEqual(payload["progress"]["study"]["minutes"], 45)
        self.assertIsNotNone(payload["progress"]["study"]["lastStudiedAt"])

        subject_payload = self.progress(subject["id"])
        self.assertEqual(subject_payload["study"]["minutes"], 45)
        self.assertEqual(subject_payload["study"]["sessions"], 1)

    def test_duplicate_activity_is_not_counted_twice(self):
        subject, units = self.fresh()
        topic = units[0]["topics"][0]
        path = f"/api/progress/topics/{topic['id']}/activities"
        body = {
            "subjectId": subject["id"],
            "kind": "study",
            "minutes": 30,
            "duplicateKey": "session-123",
        }
        first = self.client.post(path, json=body)
        self.assertEqual(first.status_code, 201, first.get_json())
        second = self.client.post(path, json=body)
        self.assertEqual(second.status_code, 200, second.get_json())
        self.assertTrue(second.get_json()["duplicate"])
        self.assertEqual(
            first.get_json()["activity"]["id"], second.get_json()["activity"]["id"]
        )
        payload = self.progress(subject["id"])
        self.assertEqual(payload["study"]["minutes"], 30)
        self.assertEqual(payload["study"]["sessions"], 1)

    def test_activity_rejects_a_topic_from_another_subject(self):
        subject, _ = self.fresh()
        other, other_units = self.fresh("Database Systems", DATABASE_UNITS)
        response = self.client.post(
            f"/api/progress/topics/{other_units[0]['topics'][0]['id']}/activities",
            json={"subjectId": subject["id"], "kind": "study", "minutes": 20},
        )
        self.assertEqual(response.status_code, 404, response.get_json())

    def test_scored_mcq_submission_creates_mastery_with_limited_confidence(self):
        subject, units = self.fresh()
        question = self.create_mcq(subject, units[0], units[0]["topics"][0])
        self.practise(subject, question, selected="A")

        payload = self.topic(subject["id"], units[0]["topics"][0]["id"])
        self.assertEqual(payload["practice"]["mcqScorable"], 1)
        self.assertEqual(payload["practice"]["mcqCorrect"], 1)
        self.assertEqual(payload["practice"]["accuracy"], 1.0)
        self.assertIsNotNone(payload["mastery"]["score"])
        self.assertEqual(payload["mastery"]["confidence"], "low")
        self.assertIn("1 scored attempt", payload["mastery"]["note"])

    def test_descriptive_answer_is_saved_but_never_marked_correct(self):
        subject, units = self.fresh()
        question = self.create_descriptive(subject, units[0], units[0]["topics"][1])
        self.practise(subject, question, answer="Deadlocks need four conditions.")

        payload = self.topic(subject["id"], units[0]["topics"][1]["id"])
        self.assertEqual(payload["practice"]["writtenAttempts"], 1)
        self.assertEqual(payload["practice"]["mcqScorable"], 0)
        self.assertIsNone(payload["mastery"]["score"])
        self.assertEqual(payload["mastery"]["confidence"], "unavailable")

    def test_in_progress_practice_is_not_counted(self):
        subject, units = self.fresh()
        topic = units[0]["topics"][0]
        question = self.create_mcq(subject, units[0], topic)
        created = self.client.post(
            "/api/practice-sets",
            json={
                "subjectId": subject["id"],
                "title": "Unfinished drill",
                "questionIds": [question["id"]],
            },
        )
        set_row = created.get_json()
        started = self.client.post(
            "/api/practice-sessions", json={"setId": set_row["id"]}
        )
        payload = started.get_json()
        item = payload["questions"][0]
        self.client.post(
            f"/api/practice-sessions/{payload['session']['id']}/answers",
            json={"itemId": item["id"], "selectedOption": "A"},
        )

        progress = self.topic(subject["id"], topic["id"])
        self.assertEqual(progress["practice"]["mcqScorable"], 0)
        self.assertIsNone(progress["mastery"]["score"])

    def test_wrong_answers_mark_the_topic_weak_with_reasons(self):
        subject, units = self.fresh()
        topic = units[0]["topics"][0]
        for _ in range(2):
            question = self.create_mcq(subject, units[0], topic)
            self.practise(subject, question, selected="B")

        payload = self.topic(subject["id"], topic["id"])
        self.assertEqual(payload["practice"]["mcqCorrect"], 0)
        self.assertEqual(payload["practice"]["mcqIncorrect"], 2)
        self.assertEqual(payload["practice"]["accuracy"], 0.0)
        self.assertTrue(payload["weak"]["isWeak"])
        self.assertIn(
            "Low multiple-choice accuracy (0%)", payload["weak"]["reasons"]
        )
        self.assertIn("2 incorrect multiple-choice answers", payload["weak"]["reasons"])

    def test_weak_topics_endpoint_lists_reasons(self):
        subject, units = self.fresh()
        topic = units[0]["topics"][0]
        self.client.patch(
            f"/api/progress/topics/{topic['id']}",
            json={"subjectId": subject["id"], "status": "completed"},
        )
        question = self.create_mcq(subject, units[0], topic)
        self.practise(subject, question, selected="A")

        response = self.client.get(
            f"/api/progress/weak-topics?subjectId={subject['id']}"
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        payload = response.get_json()
        weak_ids = [entry["topicId"] for entry in payload["weakTopics"]]
        self.assertNotIn(topic["id"], weak_ids)
        self.assertEqual(payload["total"], len(payload["weakTopics"]))
        self.assertIn("evidence", payload["notice"].lower())

    def test_progress_overview_reports_subjects_and_totals(self):
        subject, _ = self.fresh()
        response = self.client.get("/api/progress")
        self.assertEqual(response.status_code, 200, response.get_json())
        payload = response.get_json()
        ids = [entry["subjectId"] for entry in payload["subjects"]]
        self.assertIn(subject["id"], ids)
        self.assertGreaterEqual(payload["overall"]["topics"], 4)
        self.assertIn("server-backed", payload["notice"])

    # ------------------------------------------------------------- exam rescue

    def test_same_day_plan_fits_one_day_and_the_daily_limit(self):
        subject, _ = self.fresh()
        response = self.client.post(
            "/api/exam-plans",
            json={
                "subjectId": subject["id"],
                "examDate": iso_days(0),
                "dailyMinutes": 120,
                "intensity": "balanced",
            },
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        plan = response.get_json()
        self.assertEqual(plan["summary"]["examDays"], 1)
        self.assertEqual(plan["summary"]["availableMinutes"], 120)
        self.assertGreaterEqual(len(plan["tasks"]), 1)
        for task in plan["tasks"]:
            self.assertEqual(task["day"], 1)
        self.assertLessEqual(
            sum(task["minutes"] for task in plan["tasks"]), 120
        )

    def test_three_day_plan_respects_every_daily_limit(self):
        subject, _ = self.fresh()
        plan = self.client.post(
            "/api/exam-plans",
            json={
                "subjectId": subject["id"],
                "examDate": iso_days(3),
                "dailyMinutes": 60,
                "intensity": "balanced",
            },
        ).get_json()
        self.assertEqual(plan["summary"]["examDays"], 3)
        by_day: dict[int, int] = {}
        for task in plan["tasks"]:
            self.assertLessEqual(task["day"], 3)
            by_day[task["day"]] = by_day.get(task["day"], 0) + task["minutes"]
        self.assertTrue(by_day)
        for total in by_day.values():
            self.assertLessEqual(total, 60)
        self.assertEqual(
            plan["summary"]["plannedMinutes"],
            sum(task["minutes"] for task in plan["tasks"]),
        )

    def test_seven_day_and_custom_duration_plans_can_be_built(self):
        subject, _ = self.fresh()
        week = self.client.post(
            "/api/exam-plans",
            json={
                "subjectId": subject["id"],
                "examDate": iso_days(7),
                "dailyMinutes": 30,
                "intensity": "steady",
            },
        )
        self.assertEqual(week.status_code, 201, week.get_json())
        self.assertEqual(week.get_json()["summary"]["examDays"], 7)

        custom = self.client.post(
            "/api/exam-plans",
            json={
                "subjectId": subject["id"],
                "examDate": iso_days(17),
                "dailyMinutes": 45,
                "intensity": "focus",
            },
        )
        self.assertEqual(custom.status_code, 201, custom.get_json())
        self.assertEqual(custom.get_json()["summary"]["examDays"], 17)

        too_far = self.client.post(
            "/api/exam-plans",
            json={
                "subjectId": subject["id"],
                "examDate": iso_days(401),
                "dailyMinutes": 60,
            },
        )
        self.assertEqual(too_far.status_code, 400, too_far.get_json())

    def test_past_or_unreadable_exam_dates_are_rejected(self):
        subject, _ = self.fresh()
        for value in (iso_days(-1), "2024-13-40", "next week"):
            response = self.client.post(
                "/api/exam-plans",
                json={
                    "subjectId": subject["id"],
                    "examDate": value,
                    "dailyMinutes": 60,
                },
            )
            self.assertEqual(
                response.status_code, 400, f"{value}: {response.get_json()}"
            )

    def test_daily_minutes_outside_the_safe_range_are_rejected(self):
        subject, _ = self.fresh()
        for minutes in (5, 900, "many"):
            response = self.client.post(
                "/api/exam-plans",
                json={
                    "subjectId": subject["id"],
                    "examDate": iso_days(3),
                    "dailyMinutes": minutes,
                },
            )
            self.assertEqual(
                response.status_code, 400, f"{minutes}: {response.get_json()}"
            )

    def test_unknown_intensity_and_subject_are_rejected(self):
        subject, _ = self.fresh()
        bad_level = self.client.post(
            "/api/exam-plans",
            json={
                "subjectId": subject["id"],
                "examDate": iso_days(3),
                "dailyMinutes": 60,
                "intensity": "panic",
            },
        )
        self.assertEqual(bad_level.status_code, 400, bad_level.get_json())

        missing = self.client.post(
            "/api/exam-plans",
            json={
                "subjectId": "sub-doesnotexist",
                "examDate": iso_days(3),
                "dailyMinutes": 60,
            },
        )
        self.assertEqual(missing.status_code, 404, missing.get_json())

    def test_not_started_topics_outrank_a_completed_topic(self):
        subject, units = self.fresh()
        completed = units[0]["topics"][0]
        self.client.patch(
            f"/api/progress/topics/{completed['id']}",
            json={"subjectId": subject["id"], "status": "completed"},
        )
        plan = self.client.post(
            "/api/exam-plans",
            json={
                "subjectId": subject["id"],
                "examDate": iso_days(3),
                "dailyMinutes": 90,
            },
        ).get_json()

        first = plan["tasks"][0]
        self.assertNotEqual(first["topicTitle"], completed["name"])
        self.assertEqual(first["priorityBand"], "high")
        completed_task = next(
            (task for task in plan["tasks"] if task["topicTitle"] == completed["name"]),
            None,
        )
        if completed_task is not None:
            self.assertLess(completed_task["priorityScore"], first["priorityScore"])
            self.assertNotEqual(completed_task["priorityBand"], "high")

    def test_missing_pyq_evidence_is_stated_explicitly(self):
        subject, _ = self.fresh()
        plan = self.client.post(
            "/api/exam-plans",
            json={
                "subjectId": subject["id"],
                "examDate": iso_days(3),
                "dailyMinutes": 60,
            },
        ).get_json()
        self.assertFalse(plan["summary"]["pyqAvailable"])
        self.assertEqual(plan["evidence"]["pyqQuestions"], 0)
        self.assertIn("unavailable", plan["notice"].lower())
        self.assertIn("PYQ evidence", plan["tasks"][0]["reason"] if False else plan["notice"])

    def test_pyq_frequency_raises_a_topic_priority(self):
        subject, units = self.fresh()
        deadlocks = units[0]["topics"][1]
        self.add_pyq(subject, units[0], deadlocks, count=2)

        plan = self.client.post(
            "/api/exam-plans",
            json={
                "subjectId": subject["id"],
                "examDate": iso_days(5),
                "dailyMinutes": 120,
            },
        ).get_json()

        self.assertTrue(plan["summary"]["pyqAvailable"])
        self.assertEqual(plan["evidence"]["pyqQuestions"], 2)
        self.assertEqual(plan["evidence"]["pyqTopics"], 1)
        self.assertEqual(plan["tasks"][0]["topicTitle"], "Deadlocks")
        self.assertIn("2 previous year question(s)", plan["tasks"][0]["reason"])
        self.assertIn("historical evidence", plan["notice"])

    def test_weak_practice_performance_raises_the_topic_priority(self):
        subject, units = self.fresh()
        deadlocks = units[0]["topics"][1]
        for _ in range(2):
            question = self.create_mcq(subject, units[0], deadlocks)
            self.practise(subject, question, selected="D")

        plan = self.client.post(
            "/api/exam-plans",
            json={
                "subjectId": subject["id"],
                "examDate": iso_days(5),
                "dailyMinutes": 120,
            },
        ).get_json()

        first = plan["tasks"][0]
        self.assertEqual(first["topicTitle"], "Deadlocks")
        self.assertIn("0% MCQ accuracy", first["reason"])
        self.assertIn("Review weak topics", plan["tasks"][0]["activity"])

    def test_completing_a_session_logs_time_and_survives_a_replan(self):
        subject, units = self.fresh()
        created = self.client.post(
            "/api/exam-plans",
            json={
                "subjectId": subject["id"],
                "examDate": iso_days(3),
                "dailyMinutes": 60,
            },
        )
        plan = created.get_json()
        task = plan["tasks"][0]

        done = self.client.patch(
            f"/api/exam-plans/{plan['id']}/tasks/{task['id']}",
            json={"status": "completed"},
        )
        self.assertEqual(done.status_code, 200, done.get_json())
        updated = done.get_json()
        self.assertEqual(updated["summary"]["completedTasks"], 1)
        self.assertEqual(
            updated["summary"]["planCompletion"],
            round(100 / len(plan["tasks"])),
        )

        progress = self.progress(subject["id"])
        self.assertEqual(progress["study"]["minutes"], task["minutes"])

        replanned = self.client.post(f"/api/exam-plans/{plan['id']}/replan", json={})
        self.assertEqual(replanned.status_code, 200, replanned.get_json())
        revised = replanned.get_json()
        self.assertEqual(revised["summary"]["completedTasks"], 1)
        completed_tasks = [
            item for item in revised["tasks"] if item["status"] == "completed"
        ]
        self.assertEqual(len(completed_tasks), 1)
        self.assertTrue(
            all(
                item["topicId"] != task["topicId"]
                for item in revised["tasks"]
                if item["status"] == "pending"
            )
        )
        self.assertIn("kept", revised["explanation"])
        self.assertGreaterEqual(len(revised["revisions"]), 2)
        self.assertIn("Replanned", revised["lastRevision"]["reason"])

    def test_skipped_session_records_no_study_time(self):
        subject, _ = self.fresh()
        plan = self.client.post(
            "/api/exam-plans",
            json={
                "subjectId": subject["id"],
                "examDate": iso_days(3),
                "dailyMinutes": 60,
            },
        ).get_json()
        task = plan["tasks"][0]
        skipped = self.client.patch(
            f"/api/exam-plans/{plan['id']}/tasks/{task['id']}",
            json={"status": "skipped"},
        )
        self.assertEqual(skipped.status_code, 200, skipped.get_json())
        self.assertEqual(skipped.get_json()["summary"]["skippedTasks"], 1)
        self.assertEqual(self.progress(subject["id"])["study"]["minutes"], 0)

    def test_changing_the_exam_date_or_daily_minutes_replans(self):
        subject, _ = self.fresh()
        plan = self.client.post(
            "/api/exam-plans",
            json={
                "subjectId": subject["id"],
                "examDate": iso_days(4),
                "dailyMinutes": 60,
            },
        ).get_json()

        response = self.client.patch(
            f"/api/exam-plans/{plan['id']}",
            json={
                "examDate": iso_days(2),
                "dailyMinutes": 45,
                "intensity": "focus",
            },
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        updated = response.get_json()
        self.assertEqual(updated["dailyMinutes"], 45)
        self.assertEqual(updated["intensity"], "focus")
        self.assertEqual(updated["summary"]["dailyMinutes"], 45)
        self.assertEqual(updated["summary"]["examDays"], 2)
        for task in updated["tasks"]:
            self.assertLessEqual(task["day"], 2)
        self.assertGreaterEqual(len(updated["revisions"]), 2)

    def test_archived_plan_refuses_session_changes(self):
        subject, _ = self.fresh()
        plan = self.client.post(
            "/api/exam-plans",
            json={
                "subjectId": subject["id"],
                "examDate": iso_days(3),
                "dailyMinutes": 60,
            },
        ).get_json()
        archived = self.client.patch(
            f"/api/exam-plans/{plan['id']}", json={"status": "archived"}
        )
        self.assertEqual(archived.status_code, 200, archived.get_json())
        self.assertEqual(archived.get_json()["status"], "archived")

        blocked = self.client.patch(
            f"/api/exam-plans/{plan['id']}/tasks/{plan['tasks'][0]['id']}",
            json={"status": "completed"},
        )
        self.assertEqual(blocked.status_code, 400, blocked.get_json())

        replan = self.client.post(f"/api/exam-plans/{plan['id']}/replan", json={})
        self.assertEqual(replan.status_code, 400, replan.get_json())

    def test_missed_sessions_are_counted_from_the_plan_calendar(self):
        subject, _ = self.fresh()
        plan = self.client.post(
            "/api/exam-plans",
            json={
                "subjectId": subject["id"],
                "examDate": iso_days(4),
                "dailyMinutes": 60,
            },
        ).get_json()
        backdated = (today() - timedelta(days=8)).isoformat()
        execute(
            "UPDATE exam_plans SET created_at = ? WHERE id = ?",
            (f"{backdated}T08:00:00+00:00", plan["id"]),
        )
        response = self.client.get(f"/api/exam-plans/{plan['id']}")
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertGreaterEqual(response.get_json()["summary"]["missedSessions"], 1)

    def test_deleting_a_plan_removes_sessions_and_history(self):
        subject, _ = self.fresh()
        plan = self.client.post(
            "/api/exam-plans",
            json={
                "subjectId": subject["id"],
                "examDate": iso_days(3),
                "dailyMinutes": 60,
            },
        ).get_json()
        deleted = self.client.delete(f"/api/exam-plans/{plan['id']}")
        self.assertEqual(deleted.status_code, 200, deleted.get_json())
        payload = deleted.get_json()
        self.assertTrue(payload["ok"])
        self.assertGreaterEqual(payload["tasks"], 1)
        self.assertGreaterEqual(payload["revisions"], 1)

        self.assertEqual(
            self.client.get(f"/api/exam-plans/{plan['id']}").status_code, 404
        )
        tasks = query_one(
            "SELECT COUNT(*) AS n FROM exam_plan_tasks WHERE plan_id = ?",
            (plan["id"],),
        )
        revisions = query_one(
            "SELECT COUNT(*) AS n FROM exam_plan_revisions WHERE plan_id = ?",
            (plan["id"],),
        )
        self.assertEqual(tasks["n"], 0)
        self.assertEqual(revisions["n"], 0)

    def test_plan_and_listing_handle_missing_identifiers(self):
        self.assertEqual(self.client.get("/api/exam-plans/p-doesnotexist").status_code, 404)
        self.assertEqual(
            self.client.post("/api/exam-plans/p-doesnotexist/replan", json={}).status_code,
            404,
        )
        self.assertEqual(
            self.client.delete("/api/exam-plans/p-doesnotexist").status_code, 404
        )
        self.assertEqual(
            self.client.patch("/api/exam-plans/p-doesnotexist", json={"status": "archived"}).status_code,
            404,
        )
        listing = self.client.get("/api/exam-plans?subjectId=sub-doesnotexist")
        self.assertEqual(listing.status_code, 404, listing.get_json())

    def test_subject_deletion_cleans_progress_and_plans(self):
        subject, units = self.fresh("Disposable Subject")
        topic = units[0]["topics"][0]
        self.client.patch(
            f"/api/progress/topics/{topic['id']}",
            json={"subjectId": subject["id"], "status": "completed"},
        )
        self.client.post(
            f"/api/progress/topics/{topic['id']}/activities",
            json={"subjectId": subject["id"], "kind": "revision", "minutes": 20},
        )
        self.client.post(
            "/api/exam-plans",
            json={
                "subjectId": subject["id"],
                "examDate": iso_days(3),
                "dailyMinutes": 60,
            },
        )

        counts = self.client.get(f"/api/subjects/{subject['id']}/counts").get_json()
        self.assertGreaterEqual(counts["progressTopics"], 1)
        self.assertGreaterEqual(counts["studyActivities"], 1)
        self.assertGreaterEqual(counts["examPlans"], 1)

        deleted = self.client.delete(f"/api/subjects/{subject['id']}")
        self.assertEqual(deleted.status_code, 200, deleted.get_json())
        self.assertEqual(
            self.client.get(f"/api/subjects/{subject['id']}/counts").status_code, 404
        )

        for table in ("topic_progress", "study_activities", "exam_plans"):
            row = query_one(
                f"SELECT COUNT(*) AS n FROM {table} WHERE subject_id = ?",
                (subject["id"],),
            )
            self.assertEqual(row["n"], 0, table)


    def test_reset_progress_clears_learner_state_and_preserves_content(self):
        subject_a, units_a = self.fresh("Reset Subject A")
        subject_b, units_b = self.fresh("Reset Subject B")
        topic_a = units_a[0]["topics"][0]
        topic_b = units_b[0]["topics"][0]

        # Mark progress and log study time on both subjects.
        self.client.patch(
            f"/api/progress/topics/{topic_a['id']}",
            json={"subjectId": subject_a["id"], "status": "completed"},
        )
        self.client.patch(
            f"/api/progress/topics/{topic_b['id']}",
            json={"subjectId": subject_b["id"], "status": "in_progress"},
        )
        self.client.post(
            f"/api/progress/topics/{topic_a['id']}/activities",
            json={"subjectId": subject_a["id"], "kind": "study", "minutes": 25},
        )

        # Create an exam plan, then complete one of its sessions.
        plan_response = self.client.post(
            "/api/exam-plans",
            json={
                "subjectId": subject_a["id"],
                "examDate": iso_days(5),
                "dailyMinutes": 60,
            },
        )
        self.assertEqual(plan_response.status_code, 201, plan_response.get_json())
        plan = plan_response.get_json()
        task = plan["tasks"][0]
        self.client.patch(
            f"/api/exam-plans/{plan['id']}/tasks/{task['id']}",
            json={"status": "completed"},
        )

        # Seed a practice session, answer and result directly so the reset's
        # cascade over practice data is exercised.
        from database.db import execute as db_execute

        session_id = f"sess-{uuid.uuid4().hex[:8]}"
        result_id = f"res-{uuid.uuid4().hex[:8]}"
        db_execute(
            "INSERT INTO practice_sessions (id, subject_id, title, status, "
            "started_at, submitted_at, updated_at) VALUES (?, ?, ?, "
            "'submitted', ?, ?, ?)",
            (session_id, subject_a["id"], "Seed", "2026-01-01T00:00:00+00:00", "2026-01-01T00:10:00+00:00", "2026-01-01T00:10:00+00:00"),
        )
        db_execute(
            "INSERT INTO practice_results (id, session_id, subject_id, "
            "total_questions, created_at) VALUES (?, ?, ?, 1, ?)",
            (result_id, session_id, subject_a["id"], "2026-01-01T00:10:00+00:00"),
        )

        # Content counts before reset.
        subjects_before = query_one("SELECT COUNT(*) AS n FROM subjects")["n"]
        units_before = query_one("SELECT COUNT(*) AS n FROM units")["n"]
        topics_before = query_one("SELECT COUNT(*) AS n FROM topics")["n"]
        sets_before = query_one("SELECT COUNT(*) AS n FROM practice_sets")["n"]
        questions_before = query_one("SELECT COUNT(*) AS n FROM question_bank")["n"]
        plans_before = query_one("SELECT COUNT(*) AS n FROM exam_plans")["n"]

        # Reset requires explicit confirmation.
        refused = self.client.post("/api/progress/reset", json={})
        self.assertEqual(refused.status_code, 400, refused.get_json())

        response = self.client.post("/api/progress/reset", json={"confirm": True})
        self.assertEqual(response.status_code, 200, response.get_json())
        payload = response.get_json()
        self.assertTrue(payload["ok"])
        self.assertGreaterEqual(payload["reset"]["topicsReset"], 4)
        self.assertGreaterEqual(payload["reset"]["studyActivitiesDeleted"], 1)
        self.assertGreaterEqual(payload["reset"]["practiceSessionsDeleted"], 1)
        self.assertGreaterEqual(payload["reset"]["examTasksReset"], 1)

        # Progress is clean.
        for subject in (subject_a, subject_b):
            progress = self.progress(subject["id"])
            self.assertEqual(progress["summary"]["completed"], 0)
            self.assertEqual(progress["summary"]["inProgress"], 0)
            self.assertEqual(progress["summary"]["needsRevision"], 0)
            self.assertEqual(progress["study"]["minutes"], 0)
            self.assertEqual(progress["study"]["sessions"], 0)
            self.assertEqual(progress["practice"]["mcqScorable"], 0)
            for topic in progress["topics"]:
                self.assertEqual(topic["status"], "not_started")
                self.assertIsNone(topic["mastery"]["score"])

        for table in ("topic_progress", "study_activities", "practice_sessions", "practice_results"):
            row = query_one(f"SELECT COUNT(*) AS n FROM {table}")
            self.assertEqual(row["n"], 0, table)

        plan_after = self.client.get(f"/api/exam-plans/{plan['id']}").get_json()
        self.assertEqual(plan_after["summary"]["completedTasks"], 0)
        self.assertEqual(plan_after["summary"]["planCompletion"], 0)
        self.assertTrue(all(task["status"] == "pending" for task in plan_after["tasks"]))

        # Content is untouched.
        self.assertEqual(query_one("SELECT COUNT(*) AS n FROM subjects")["n"], subjects_before)
        self.assertEqual(query_one("SELECT COUNT(*) AS n FROM units")["n"], units_before)
        self.assertEqual(query_one("SELECT COUNT(*) AS n FROM topics")["n"], topics_before)
        self.assertEqual(query_one("SELECT COUNT(*) AS n FROM practice_sets")["n"], sets_before)
        self.assertEqual(query_one("SELECT COUNT(*) AS n FROM question_bank")["n"], questions_before)
        self.assertEqual(query_one("SELECT COUNT(*) AS n FROM exam_plans")["n"], plans_before)

        # Idempotent: a second reset succeeds with nothing to clear.
        second = self.client.post("/api/progress/reset", json={"confirm": True})
        self.assertEqual(second.status_code, 200, second.get_json())

    if __name__ == "__main__":
        unittest.main()
