"""Phase 4.3 question intelligence and subject management tests.

The tests use their own temporary database and upload folders and never touch the
project data. Generation is exercised with the AI provider mocked, so no network
call is made. Run from the backend directory:

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import io
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

_TEST_ROOT = tempfile.mkdtemp(prefix="semaura-questions-tests-")

os.environ["DATABASE_PATH"] = os.path.join(_TEST_ROOT, "questions-test.db")
os.environ["UPLOAD_DIR"] = os.path.join(_TEST_ROOT, "uploads")
os.environ["MATERIAL_DIR"] = os.path.join(_TEST_ROOT, "materials")
os.environ["PYQ_DIR"] = os.path.join(_TEST_ROOT, "pyq")
os.environ["MAX_MATERIAL_MB"] = "1"
os.environ["MAX_PYQ_MB"] = "1"
os.environ.setdefault("LLM_API_KEY", "test-key")

from app import create_app  # noqa: E402
from auth_helpers import register_and_login  # noqa: E402
from config import MATERIAL_DIR, PYQ_DIR, UPLOAD_DIR  # noqa: E402
from database.db import query_one  # noqa: E402
from errors import AiUnavailable  # noqa: E402
from models import material as material_model  # noqa: E402
from models import pyq as pyq_model  # noqa: E402
from models import question as question_model  # noqa: E402
from models import subject as subject_model  # noqa: E402
from models import syllabus as syllabus_model  # noqa: E402
from services import material_service, pyq_service  # noqa: E402
from services import question_intelligence_service, subject_service  # noqa: E402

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


def make_subject(name: str, units=SYLLABUS_UNITS, *, with_syllabus: bool = True) -> dict:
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


def paper_bytes(lines: list[str]) -> bytes:
    import fitz

    document = fitz.open()
    page = document.new_page()
    y = 80
    for line in lines:
        page.insert_text((56, y), line, fontsize=10)
        y += 15
    data = document.tobytes()
    document.close()
    return data


def prompt_text(label: str) -> str:
    return (
        f"{label}: compare two designs, state the trade-off and justify the choice "
        "with one worked example."
    )


def ai_payload(
    *,
    marks: int = 8,
    count: int = 2,
    topic: str = "Scheduling",
    difficulty: str = "medium",
    question_type: str = "descriptive",
    start: int = 1,
) -> dict:
    labels = [
        "Compare round robin and priority scheduling",
        "Explain deadlock prevention with resource ordering",
        "Discuss paging against segmentation for a large program",
        "Describe virtual memory demand paging on a small machine",
        "Design a two-level queue scheduler for an interactive server",
        "Justify a kernel design for interrupt handling",
    ]
    questions = []
    for index in range(count):
        label = labels[(start + index) % len(labels)]
        item = {
            "text": prompt_text(label),
            "marks": marks,
            "difficulty": difficulty,
            "question_type": question_type,
            "topic_name": topic,
            "explanation": "Practises the reasoning this syllabus topic requires.",
        }
        if question_type == "multiple_choice":
            item["options"] = [
                "Ready queue ordering",
                "Memory frames",
                "Disk blocks",
                "Cache lines",
            ]
            item["correct_option"] = "A"
        questions.append(item)
    return {"title": "Scheduling practice", "questions": questions, "warnings": []}


class QuestionIntelligenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = create_app()
        cls.app.testing = True
        cls.client = cls.app.test_client()
        cls.test_email = "question@example.com"
        cls.test_password = "Passw0rd!"
        cls.user_id = register_and_login(cls.client, email=cls.test_email, password=cls.test_password)
        global _TEST_USER_ID
        _TEST_USER_ID = cls.user_id

        cls.subject = make_subject("Operating Systems")
        units = syllabus_model.load_units(cls.subject["id"])
        cls.unit_one = units[0]
        cls.unit_two = units[1]
        cls.scheduling = units[0]["topics"][0]
        cls.deadlocks = units[0]["topics"][1]

        cls.other = make_subject("Database Systems", DATABASE_UNITS)
        other_units = syllabus_model.load_units(cls.other["id"])
        cls.other_topic = other_units[0]["topics"][0]

    def setUp(self) -> None:
        self.created: list[str] = []

    def tearDown(self) -> None:
        for subject_id in self.created:
            self.client.delete(f"/api/subjects/{subject_id}")

    # -------------------------------------------------------------- helpers

    def new_subject(self, name: str, units=SYLLABUS_UNITS, *, with_syllabus=True):
        subject = make_subject(name, units, with_syllabus=with_syllabus)
        self.created.append(subject["id"])
        return subject

    def create_question(self, text: str, **overrides):
        payload = {
            "subjectId": self.subject["id"],
            "text": text,
            "marks": 8,
            "difficulty": "medium",
            "questionType": "descriptive",
            "source": "manual",
        }
        payload.update(overrides)
        return self.client.post("/api/questions", json=payload)

    def create_mcq(self, text: str, *, correct="A", marks=2, subject_id=None):
        return self.client.post(
            "/api/questions",
            json={
                "subjectId": subject_id or self.subject["id"],
                "text": text,
                "marks": marks,
                "difficulty": "easy",
                "questionType": "multiple_choice",
                "source": "manual",
                "options": [
                    "Ready queue ordering",
                    "Memory frames",
                    "Disk blocks",
                    "Cache lines",
                ],
                "correctOption": correct,
            },
        )

    def generate(self, *, ai=None, error=None, subject_id=None, **fields):
        body = {
            "subjectId": subject_id or self.subject["id"],
            "marks": 8,
            "difficulty": "medium",
            "count": 2,
            "questionType": "descriptive",
            "save": False,
        }
        body.update(fields)
        target = question_intelligence_service.ai_service
        if error is not None:
            context = patch.object(target, "complete_json", side_effect=error)
        else:
            context = patch.object(target, "complete_json", return_value=ai)
        with context:
            return self.client.post("/api/questions/generate", json=body)

    def bank(self, **params):
        query = "&".join(f"{key}={value}" for key, value in params.items())
        response = self.client.get(
            f"/api/questions?subjectId={self.subject['id']}{'&' + query if query else ''}"
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()["questions"]

    def make_practice_set(self, question_ids, **overrides):
        body = {
            "subjectId": self.subject["id"],
            "questionIds": question_ids,
            "title": "Unit 1 drill",
            "config": {
                "unitIds": [self.unit_one["id"]],
                "topicIds": [self.scheduling["id"]],
                "marks": [2, 8],
                "difficulties": ["medium"],
                "count": len(question_ids),
                "includePyq": True,
                "includeGenerated": True,
                "includeManual": True,
            },
        }
        body.update(overrides)
        return self.client.post("/api/practice-sets", json=body)

    def upload_material(self, subject_id: str, text: str, name: str = "notes.txt"):
        return self.client.post(
            "/api/materials",
            data={
                "subject_id": subject_id,
                "file": (io.BytesIO(text.encode("utf-8")), name),
            },
            content_type="multipart/form-data",
        )

    def upload_paper(self, subject_id: str, year: int, lines: list[str]):
        return self.client.post(
            "/api/pyq/papers",
            data={
                "subject_id": subject_id,
                "exam_year": str(year),
                "exam_term": "November/December",
                "file": (io.BytesIO(paper_bytes(lines)), f"{year}.pdf"),
            },
            content_type="multipart/form-data",
        )

    # ------------------------------------------------------ question bank

    def test_question_creation_and_filters(self):
        response = self.create_question(
            prompt_text("Compare priority queues"),
            marks=8,
            difficulty="hard",
            questionType="application",
            topicId=self.scheduling["id"],
            explanation="Practises scheduler comparisons.",
            answerReference="Compare waiting times per queue.",
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        body = response.get_json()
        self.assertEqual(body["source"], "manual")
        self.assertEqual(body["reviewStatus"], "approved")
        self.assertEqual(body["marks"], 8)
        self.assertEqual(body["difficulty"], "hard")
        self.assertEqual(body["questionType"], "application")
        self.assertEqual(body["topicName"], "Scheduling")
        self.assertEqual(body["unitTitle"], "Process management")
        self.assertEqual(body["unitNumber"], 1)

        questions = self.bank()
        self.assertIn(body["id"], [item["id"] for item in questions])
        self.assertIn(body["id"], [item["id"] for item in self.bank(marks=8)])
        self.assertIn(body["id"], [item["id"] for item in self.bank(difficulty="hard")])
        self.assertIn(
            body["id"], [item["id"] for item in self.bank(topicId=self.scheduling["id"])]
        )
        self.assertIn(body["id"], [item["id"] for item in self.bank(source="manual")])
        self.assertIn(body["id"], [item["id"] for item in self.bank(review="approved")])
        self.assertIn(
            body["id"], [item["id"] for item in self.bank(query="priority queues")]
        )
        self.assertEqual(
            [item["id"] for item in self.bank(marks=16) if item["id"] == body["id"]],
            [],
        )

        self.assertEqual(self.client.get("/api/questions?marks=8").status_code, 400)
        self.assertEqual(
            self.client.get(
                f"/api/questions?subjectId={self.subject['id']}&difficulty=impossible"
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.get(
                f"/api/questions?subjectId={self.subject['id']}&source=lecture"
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.get(
                f"/api/questions?subjectId={self.subject['id']}&review=maybe"
            ).status_code,
            400,
        )

    def test_invalid_question_inputs(self):
        blank = self.client.post(
            "/api/questions", json={"subjectId": self.subject["id"], "text": "short"}
        )
        self.assertEqual(blank.status_code, 400)

        missing_subject = self.client.post(
            "/api/questions", json={"text": prompt_text("Orphan question")}
        )
        self.assertEqual(missing_subject.status_code, 400)

        unknown_subject = self.client.post(
            "/api/questions",
            json={"subjectId": "sub-missing", "text": prompt_text("Nowhere")},
        )
        self.assertEqual(unknown_subject.status_code, 404)

        bad_marks = self.create_question(prompt_text("Bad marks"), marks=0)
        self.assertEqual(bad_marks.status_code, 400)

        bad_type = self.create_question(
            prompt_text("Bad type"), questionType="essay"
        )
        self.assertEqual(bad_type.status_code, 400)

        no_options = self.client.post(
            "/api/questions",
            json={
                "subjectId": self.subject["id"],
                "text": prompt_text("Multiple choice without options"),
                "questionType": "multiple_choice",
                "source": "manual",
            },
        )
        self.assertEqual(no_options.status_code, 400)

        foreign_topic = self.create_question(
            prompt_text("Foreign topic"), topicId=self.other_topic["id"]
        )
        self.assertEqual(foreign_topic.status_code, 400)

        created = self.create_question(prompt_text("Editable question"))
        question_id = created.get_json()["id"]
        self.assertEqual(self.client.patch("/api/questions/qb-missing", json={}).status_code, 404)
        self.assertEqual(
            self.client.patch(f"/api/questions/{question_id}", json={}).status_code, 400
        )
        patched = self.client.patch(
            f"/api/questions/{question_id}",
            json={"marks": 16, "difficulty": "hard", "reviewStatus": "approved"},
        )
        self.assertEqual(patched.status_code, 200, patched.get_json())
        self.assertEqual(patched.get_json()["marks"], 16)
        self.assertEqual(patched.get_json()["difficulty"], "hard")

        removed = self.client.delete(f"/api/questions/{question_id}")
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(self.client.get(f"/api/questions/{question_id}").status_code, 404)
        self.assertEqual(
            self.client.delete(f"/api/questions/{question_id}").status_code, 404
        )

    # -------------------------------------------------------- generation

    def test_generation_saves_labelled_pending_questions(self):
        before = len(self.bank())
        response = self.generate(
            ai=ai_payload(count=2), save=True, topicId=self.scheduling["id"]
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        body = response.get_json()
        self.assertEqual(body["saved"], 2)
        self.assertEqual(body["generated"], 2)
        self.assertEqual(body["materialChars"], 0)
        self.assertTrue(any("AI-generated" in warning for warning in body["warnings"]))
        self.assertEqual(body["questions"][0]["source"], "ai_generated")
        self.assertEqual(body["questions"][0]["reviewStatus"], "pending")
        self.assertEqual(body["questions"][0]["marks"], 8)
        self.assertEqual(body["questions"][0]["topicName"], "Scheduling")
        self.assertEqual(body["questions"][0]["unitNumber"], 1)

        stored = self.client.get(f"/api/questions/{body['questions'][0]['id']}")
        self.assertEqual(stored.status_code, 200)
        self.assertEqual(stored.get_json()["source"], "ai_generated")
        self.assertEqual(stored.get_json()["reviewStatus"], "pending")
        self.assertNotEqual(stored.get_json()["createdAt"], "")

        self.assertEqual(len(self.bank()), before + 2)
        pending = self.bank(review="pending", source="ai_generated")
        self.assertGreaterEqual(len(pending), 2)

        approved = self.client.patch(
            f"/api/questions/{body['questions'][0]['id']}",
            json={"reviewStatus": "approved"},
        )
        self.assertEqual(approved.status_code, 200)
        rejected = self.client.patch(
            f"/api/questions/{body['questions'][1]['id']}",
            json={"reviewStatus": "rejected"},
        )
        self.assertEqual(rejected.status_code, 200)

    def test_generation_preview_is_not_persisted(self):
        before = len(self.bank())
        response = self.generate(ai=ai_payload(count=2))
        self.assertEqual(response.status_code, 200, response.get_json())
        body = response.get_json()
        self.assertEqual(body["saved"], 0)
        self.assertEqual(len(body["questions"]), 2)
        self.assertIsNone(body["questions"][0]["id"])
        self.assertEqual(len(self.bank()), before)

    def test_generation_provider_failure_saves_nothing(self):
        before = len(self.bank())
        response = self.generate(
            error=AiUnavailable("The AI provider could not be reached."), save=True
        )
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.get_json()["error"]["code"], "ai_unavailable")
        self.assertEqual(len(self.bank()), before)

    def test_generation_skips_duplicate_wording(self):
        existing = self.create_question(prompt_text("Compare round robin and priority"))
        self.assertEqual(existing.status_code, 201)
        ai = {
            "title": "Repeat",
            "questions": [
                {
                    "text": prompt_text("Compare round robin and priority"),
                    "marks": 8,
                    "difficulty": "medium",
                    "question_type": "descriptive",
                    "topic_name": "Scheduling",
                }
            ],
            "warnings": [],
        }
        before = len(self.bank())
        response = self.generate(ai=ai, save=True)
        self.assertEqual(response.status_code, 200, response.get_json())
        body = response.get_json()
        self.assertEqual(body["generated"], 0)
        self.assertEqual(body["saved"], 0)
        self.assertGreaterEqual(body["skipped"], 1)
        self.assertEqual(len(self.bank()), before)

    def test_generation_respects_requested_marks(self):
        ai = ai_payload(marks=16, count=1, start=4)
        response = self.generate(ai=ai, marks=8, save=True)
        self.assertEqual(response.status_code, 200, response.get_json())
        body = response.get_json()
        self.assertEqual(body["questions"][0]["marks"], 8)
        self.assertTrue(body["questions"][0]["explanation"] != "")
        self.assertTrue(
            any("requested 8" in warning for warning in body["warnings"]),
            body["warnings"],
        )

    def test_generation_validates_the_scope(self):
        foreign_topic = self.generate(
            ai=ai_payload(topic="Normalization"), topicId=self.other_topic["id"]
        )
        self.assertEqual(foreign_topic.status_code, 400)

        foreign_unit = self.generate(
            ai=ai_payload(), unitId="unit-missing"
        )
        self.assertEqual(foreign_unit.status_code, 400)

        too_many = self.generate(ai=ai_payload(), count=50)
        self.assertEqual(too_many.status_code, 400)

        bad_type = self.generate(ai=ai_payload(), questionType="essay")
        self.assertEqual(bad_type.status_code, 400)

    # -------------------------------------------------------- practice sets

    def test_practice_set_creation_and_retrieval(self):
        first = self.create_question(prompt_text("Set question one"), marks=2)
        second = self.create_question(prompt_text("Set question two"), marks=8)
        ids = [first.get_json()["id"], second.get_json()["id"]]

        created = self.make_practice_set(ids)
        self.assertEqual(created.status_code, 201, created.get_json())
        body = created.get_json()
        self.assertEqual(body["title"], "Unit 1 drill")
        self.assertEqual(body["questionCount"], 2)
        self.assertEqual(len(body["items"]), 2)
        self.assertEqual(body["items"][0]["questionId"], ids[0])
        self.assertEqual(body["config"]["marks"], [2, 8])
        self.assertTrue(body["config"]["includePyq"])

        listing = self.client.get(
            f"/api/practice-sets?subjectId={self.subject['id']}"
        )
        self.assertEqual(listing.status_code, 200)
        self.assertIn(body["id"], [item["id"] for item in listing.get_json()["sets"]])

        detail = self.client.get(f"/api/practice-sets/{body['id']}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.get_json()["questionCount"], 2)

        renamed = self.client.patch(
            f"/api/practice-sets/{body['id']}",
            json={"title": "Renamed drill", "questionIds": [ids[1]]},
        )
        self.assertEqual(renamed.status_code, 200, renamed.get_json())
        self.assertEqual(renamed.get_json()["title"], "Renamed drill")
        self.assertEqual(renamed.get_json()["questionCount"], 1)
        self.assertEqual(renamed.get_json()["items"][0]["questionId"], ids[1])

        empty_patch = self.client.patch(f"/api/practice-sets/{body['id']}", json={})
        self.assertEqual(empty_patch.status_code, 400)

        removed = self.client.delete(f"/api/practice-sets/{body['id']}")
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(
            self.client.get(f"/api/practice-sets/{body['id']}").status_code, 404
        )
        # Deleting a set never deletes the questions it practised.
        self.assertEqual(
            self.client.get(f"/api/questions/{ids[0]}").status_code, 200
        )
        self.assertEqual(
            self.client.delete(f"/api/practice-sets/{body['id']}").status_code, 404
        )

    def test_practice_set_validation(self):
        empty = self.client.post(
            "/api/practice-sets",
            json={"subjectId": self.subject["id"], "questionIds": []},
        )
        self.assertEqual(empty.status_code, 400)

        missing_subject = self.client.post(
            "/api/practice-sets", json={"questionIds": ["qb-missing"]}
        )
        self.assertEqual(missing_subject.status_code, 400)

        unknown_subject = self.client.post(
            "/api/practice-sets",
            json={"subjectId": "sub-missing", "questionIds": ["qb-missing"]},
        )
        self.assertEqual(unknown_subject.status_code, 404)

        foreign = self.client.post(
            "/api/questions",
            json={
                "subjectId": self.other["id"],
                "text": prompt_text("Relational algebra set question"),
                "marks": 8,
                "source": "manual",
            },
        )
        self.assertEqual(foreign.status_code, 201)
        foreign_id = foreign.get_json()["id"]
        mixed = self.client.post(
            "/api/practice-sets",
            json={"subjectId": self.subject["id"], "questionIds": [foreign_id]},
        )
        self.assertEqual(mixed.status_code, 400)

        unknown_question = self.client.post(
            "/api/practice-sets",
            json={"subjectId": self.subject["id"], "questionIds": ["qb-missing"]},
        )
        self.assertEqual(unknown_question.status_code, 400)

        listing = self.client.get("/api/practice-sets")
        self.assertEqual(listing.status_code, 400)

    # -------------------------------------------------- practice sessions

    def test_session_answering_and_objective_results(self):
        first = self.create_mcq(prompt_text("Choose the ready queue rule"), correct="A")
        second = self.create_mcq(prompt_text("Choose the frame replacement rule"), correct="A")
        third = self.create_mcq(prompt_text("Choose the disk scheduling rule"), correct="A")
        written = self.create_question(
            prompt_text("Describe a two-level scheduler"), marks=8
        )
        ids = [
            first.get_json()["id"],
            second.get_json()["id"],
            third.get_json()["id"],
            written.get_json()["id"],
        ]

        created_set = self.make_practice_set(ids)
        self.assertEqual(created_set.status_code, 201, created_set.get_json())
        set_id = created_set.get_json()["id"]

        started = self.client.post("/api/practice-sessions", json={"setId": set_id})
        self.assertEqual(started.status_code, 201, started.get_json())
        body = started.get_json()
        session_id = body["session"]["id"]
        self.assertEqual(body["session"]["status"], "in_progress")
        self.assertEqual(len(body["questions"]), 4)
        self.assertEqual(body["answers"], [])
        for question in body["questions"]:
            self.assertNotIn("correctOption", question)
            self.assertNotIn("answerReference", question)

        items = {question["questionId"]: question["id"] for question in body["questions"]}

        correct = self.client.post(
            f"/api/practice-sessions/{session_id}/answers",
            json={"itemId": items[ids[0]], "selectedOption": "A"},
        )
        self.assertEqual(correct.status_code, 200, correct.get_json())
        self.assertEqual(correct.get_json()["session"]["answeredCount"], 1)

        wrong = self.client.post(
            f"/api/practice-sessions/{session_id}/answers",
            json={"itemId": items[ids[1]], "selectedOption": "B"},
        )
        self.assertEqual(wrong.status_code, 200)

        written_answer = self.client.post(
            f"/api/practice-sessions/{session_id}/answers",
            json={
                "itemId": items[ids[3]],
                "answer": "Two levels separate interactive and batch work.",
            },
        )
        self.assertEqual(written_answer.status_code, 200)

        marked = self.client.post(
            f"/api/practice-sessions/{session_id}/answers",
            json={"itemId": items[ids[2]], "markedForReview": True},
        )
        self.assertEqual(marked.status_code, 200)
        self.assertEqual(marked.get_json()["session"]["answeredCount"], 3)

        resumed = self.client.get(f"/api/practice-sessions/{session_id}")
        self.assertEqual(resumed.status_code, 200)
        self.assertEqual(len(resumed.get_json()["answers"]), 4)

        before_submit = self.client.get(
            f"/api/practice-sessions/{session_id}/results"
        )
        self.assertEqual(before_submit.status_code, 409)
        self.assertEqual(
            before_submit.get_json()["error"]["code"], "practice_not_submitted"
        )

        submitted = self.client.post(f"/api/practice-sessions/{session_id}/submit")
        self.assertEqual(submitted.status_code, 200, submitted.get_json())
        results = submitted.get_json()
        self.assertEqual(results["totalQuestions"], 4)
        self.assertEqual(results["attempted"], 3)
        self.assertEqual(results["unanswered"], 1)
        self.assertEqual(results["mcqTotal"], 3)
        self.assertEqual(results["mcqCorrect"], 1)
        self.assertEqual(results["mcqIncorrect"], 1)
        self.assertEqual(results["scorableQuestions"], 3)
        self.assertEqual(results["marksAvailable"], 14)
        self.assertEqual(results["marksObtained"], 2)
        self.assertEqual(results["markedForReview"], 1)
        self.assertIn("written answer", results["notice"])
        self.assertTrue(results["topicBreakdown"])
        self.assertTrue(results["difficultyBreakdown"])
        self.assertTrue(results["revision"])
        reasons = {item["reason"] for item in results["revision"]}
        self.assertIn("Multiple choice answer incorrect", reasons)
        self.assertIn("Not answered", reasons)

        stored = self.client.get(f"/api/practice-sessions/{session_id}/results")
        self.assertEqual(stored.status_code, 200)
        self.assertEqual(stored.get_json()["id"], results["id"])
        self.assertEqual(stored.get_json()["marksObtained"], 2)

        again = self.client.post(f"/api/practice-sessions/{session_id}/submit")
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.get_json()["id"], results["id"])

        locked = self.client.post(
            f"/api/practice-sessions/{session_id}/answers",
            json={"itemId": items[ids[0]], "selectedOption": "A"},
        )
        self.assertEqual(locked.status_code, 400)

        history = self.client.get(
            f"/api/practice-sessions?subjectId={self.subject['id']}&status=submitted"
        )
        self.assertEqual(history.status_code, 200)
        self.assertIn(
            session_id, [item["id"] for item in history.get_json()["sessions"]]
        )

    def test_session_validation_and_invalid_ids(self):
        first = self.create_mcq(prompt_text("Choose the scheduler policy"))
        set_created = self.make_practice_set([first.get_json()["id"]])
        set_id = set_created.get_json()["id"]
        started = self.client.post("/api/practice-sessions", json={"setId": set_id})
        session_id = started.get_json()["session"]["id"]
        item_id = started.get_json()["questions"][0]["id"]

        self.assertEqual(
            self.client.post(
                "/api/practice-sessions", json={"setId": "pset-missing"}
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post("/api/practice-sessions", json={}).status_code, 400
        )
        self.assertEqual(
            self.client.get("/api/practice-sessions/pracsess-missing").status_code, 404
        )
        self.assertEqual(
            self.client.get("/api/practice-sessions/pracsess-missing/results").status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"/api/practice-sessions/{session_id}/answers",
                json={"itemId": "pracq-missing", "answer": "x"},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"/api/practice-sessions/pracsess-missing/answers",
                json={"itemId": item_id},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"/api/practice-sessions/{session_id}/answers",
                json={"itemId": item_id, "selectedOption": "Z"},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                f"/api/practice-sessions/{session_id}/answers", json={}
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.get("/api/practice-sessions?subjectId=sub-missing").status_code,
            404,
        )
        self.assertEqual(self.client.get("/api/practice-sessions").status_code, 400)

    def test_descriptive_only_session_awards_no_marks(self):
        written = self.create_question(prompt_text("Explain demand paging costs"), marks=16)
        created = self.make_practice_set([written.get_json()["id"]])
        started = self.client.post(
            "/api/practice-sessions", json={"setId": created.get_json()["id"]}
        )
        session_id = started.get_json()["session"]["id"]
        item_id = started.get_json()["questions"][0]["id"]
        self.client.post(
            f"/api/practice-sessions/{session_id}/answers",
            json={"itemId": item_id, "answer": "A written answer that needs review."},
        )
        results = self.client.post(
            f"/api/practice-sessions/{session_id}/submit"
        ).get_json()
        self.assertEqual(results["marksAvailable"], 16)
        self.assertEqual(results["marksObtained"], 0)
        self.assertEqual(results["mcqTotal"], 0)
        self.assertIn("no marks were awarded", results["notice"])
        self.assertEqual(results["unanswered"], 0)
        self.assertEqual(results["attempted"], 1)

    # ------------------------------------------------------------ PYQ link

    def test_pyq_evidence_and_practice_set_reference(self):
        subject = self.new_subject("PYQ question intelligence")
        paper_2023 = self.upload_paper(
            subject["id"],
            2023,
            [
                "SECTION A",
                "1. Explain round robin scheduling with a time quantum. (8 marks)",
                "2. Define deadlock and list its necessary conditions. (2 marks)",
            ],
        )
        self.assertEqual(paper_2023.status_code, 201, paper_2023.get_json())
        paper_2024 = self.upload_paper(
            subject["id"],
            2024,
            [
                "1. Explain round robin scheduling with a time quantum. (8 marks)",
                "2. Describe paging and segmentation. (8 marks)",
            ],
        )
        self.assertEqual(paper_2024.status_code, 201, paper_2024.get_json())

        evidence = self.client.get(
            f"/api/questions/pyq-evidence?subjectId={subject['id']}"
        )
        self.assertEqual(evidence.status_code, 200, evidence.get_json())
        body = evidence.get_json()
        self.assertEqual(body["papersUploaded"], 2)
        self.assertGreaterEqual(body["questionCount"], 3)
        self.assertEqual(body["years"], [2023, 2024])
        self.assertGreaterEqual(body["repeatedCount"], 1)
        self.assertIn("Historical evidence only", body["notice"])
        repeated = [item for item in body["items"] if item["repeated"]]
        self.assertTrue(repeated)
        self.assertEqual(repeated[0]["appearances"], 2)
        self.assertTrue(repeated[0]["years"])

        paper_questions = self.client.get(
            f"/api/pyq/papers/{paper_2023.get_json()['id']}/questions"
        )
        questions = paper_questions.get_json()["questions"]
        pyq_id = questions[0]["id"]

        created = self.client.post(
            "/api/practice-sets",
            json={"subjectId": subject["id"], "pyqQuestionIds": [pyq_id]},
        )
        self.assertEqual(created.status_code, 201, created.get_json())
        set_body = created.get_json()
        self.assertEqual(set_body["questionCount"], 1)
        self.assertEqual(set_body["items"][0]["source"], "pyq")
        self.assertEqual(set_body["items"][0]["sourceYear"], 2023)

        bank_id = set_body["items"][0]["questionId"]
        stored = self.client.get(f"/api/questions/{bank_id}")
        self.assertEqual(stored.status_code, 200)
        self.assertEqual(stored.get_json()["source"], "pyq")
        self.assertEqual(stored.get_json()["sourcePyqQuestionId"], pyq_id)

        removed = self.client.delete(f"/api/questions/{bank_id}")
        self.assertEqual(removed.status_code, 200)
        self.assertTrue(removed.get_json()["pyqPreserved"])

        still_there = self.client.get(
            f"/api/pyq/papers/{paper_2023.get_json()['id']}/questions"
        )
        self.assertIn(
            pyq_id, [item["id"] for item in still_there.get_json()["questions"]]
        )
        self.assertEqual(self.client.get(f"/api/questions/{bank_id}").status_code, 404)

    # --------------------------------------------------------- persistence

    def test_question_bank_and_results_survive_restart(self):
        created = self.create_question(prompt_text("Persist this question"), marks=8)
        question_id = created.get_json()["id"]
        mcq = self.create_mcq(prompt_text("Persist this multiple choice question"))
        set_created = self.make_practice_set(
            [question_id, mcq.get_json()["id"]], title="Persistent drill"
        )
        set_id = set_created.get_json()["id"]
        session = self.client.post("/api/practice-sessions", json={"setId": set_id})
        session_id = session.get_json()["session"]["id"]
        item_id = session.get_json()["questions"][0]["id"]
        self.client.post(
            f"/api/practice-sessions/{session_id}/answers",
            json={"itemId": item_id, "answer": "Saved before the restart."},
        )

        restarted = create_app()
        restarted.testing = True
        client = restarted.test_client()
        from auth_helpers import login
        login(client, QuestionIntelligenceTests.test_email, QuestionIntelligenceTests.test_password)
        self.assertEqual(
            client.get(f"/api/questions/{question_id}").status_code, 200
        )
        self.assertEqual(client.get(f"/api/practice-sets/{set_id}").status_code, 200)
        answers = client.get(f"/api/practice-sessions/{session_id}").get_json()["answers"]
        self.assertEqual(len(answers), 1)
        results = client.post(f"/api/practice-sessions/{session_id}/submit")
        self.assertEqual(results.status_code, 200)
        self.assertEqual(
            client.get(f"/api/practice-sessions/{session_id}/results").status_code,
            200,
        )

    def test_health_reports_question_intelligence(self):
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        body = health.get_json()
        self.assertTrue(body["ok"])
        self.assertIn("questions", body)
        self.assertGreaterEqual(body["questions"]["maxGenerate"], 1)
        self.assertGreaterEqual(body["questions"]["maxQuestionsPerSet"], 1)
        subjects = self.client.get("/api/subjects")
        self.assertEqual(subjects.status_code, 200)
        ids = [item["subject"]["id"] for item in subjects.get_json()["subjects"]]
        self.assertIn(self.subject["id"], ids)


class SubjectManagementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = create_app()
        cls.app.testing = True
        cls.client = cls.app.test_client()
        cls.test_email = "subjectmgmt@example.com"
        cls.test_password = "Passw0rd!"
        cls.user_id = register_and_login(cls.client, email=cls.test_email, password=cls.test_password)
        global _TEST_USER_ID
        _TEST_USER_ID = cls.user_id

    def setUp(self) -> None:
        self.created: list[str] = []

    def tearDown(self) -> None:
        for subject_id in self.created:
            self.client.delete(f"/api/subjects/{subject_id}")

    def new_subject(self, name: str, units=SYLLABUS_UNITS, *, with_syllabus=True):
        subject = make_subject(name, units, with_syllabus=with_syllabus)
        self.created.append(subject["id"])
        return subject

    def upload_material(self, subject_id: str, text: str, name: str = "notes.txt"):
        return self.client.post(
            "/api/materials",
            data={
                "subject_id": subject_id,
                "file": (io.BytesIO(text.encode("utf-8")), name),
            },
            content_type="multipart/form-data",
        )

    def upload_paper(self, subject_id: str, year: int, lines: list[str]):
        return self.client.post(
            "/api/pyq/papers",
            data={
                "subject_id": subject_id,
                "exam_year": str(year),
                "file": (io.BytesIO(paper_bytes(lines)), f"{year}.pdf"),
            },
            content_type="multipart/form-data",
        )

    def counts(self, subject_id: str) -> dict:
        response = self.client.get(f"/api/subjects/{subject_id}/counts")
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()

    def test_counts_for_an_empty_subject(self):
        subject = self.new_subject("Empty subject", with_syllabus=False)
        counts = self.counts(subject["id"])
        self.assertEqual(counts["units"], 0)
        self.assertEqual(counts["topics"], 0)
        self.assertEqual(counts["materials"], 0)
        self.assertEqual(counts["papers"], 0)
        self.assertEqual(counts["questions"], 0)
        self.assertEqual(counts["practiceSets"], 0)
        self.assertEqual(counts["files"], 0)
        self.assertEqual(counts["subjectId"], subject["id"])

        missing = self.client.get("/api/subjects/sub-missing/counts")
        self.assertEqual(missing.status_code, 404)

    def test_delete_empty_subject(self):
        subject = self.new_subject("Delete empty subject", with_syllabus=False)
        response = self.client.delete(f"/api/subjects/{subject['id']}")
        self.assertEqual(response.status_code, 200, response.get_json())
        body = response.get_json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["subjectId"], subject["id"])
        self.assertEqual(body["counts"]["units"], 0)
        self.assertEqual(body["filesRemoved"], 0)
        self.assertEqual(body["filesFailed"], [])
        self.assertIsNone(subject_model.get_subject(subject["id"]))
        self.assertEqual(
            self.client.get(f"/api/subjects/{subject['id']}").status_code, 404
        )
        self.assertEqual(
            self.client.get(f"/api/subjects/{subject['id']}/counts").status_code, 404
        )

    def test_delete_subject_with_syllabus(self):
        subject = self.new_subject("Delete syllabus subject")
        units = syllabus_model.load_units(subject["id"])
        document = syllabus_model.document_for_subject(subject["id"])
        stored = UPLOAD_DIR / subject["id"] / document["stored_name"]
        stored.parent.mkdir(parents=True, exist_ok=True)
        stored.write_bytes(b"%PDF-1.4 stored syllabus")

        counts = self.counts(subject["id"])
        self.assertEqual(counts["units"], 2)
        self.assertGreaterEqual(counts["topics"], 4)

        deleted = self.client.delete(f"/api/subjects/{subject['id']}")
        self.assertEqual(deleted.status_code, 200, deleted.get_json())
        self.assertEqual(deleted.get_json()["filesRemoved"], 1)
        self.assertFalse(stored.exists())
        self.assertIsNone(syllabus_model.get_document(document["id"]))
        self.assertEqual(units[0]["topics"][0]["name"], "Scheduling")
        leftovers = query_one(
            "SELECT COUNT(*) AS remaining FROM units WHERE subject_id = ?",
            (subject["id"],),
        )
        self.assertEqual(leftovers["remaining"], 0)

    def test_delete_subject_with_materials_and_pyq_files(self):
        subject = self.new_subject("Delete uploads subject")
        material = self.upload_material(
            subject["id"], "Scheduling notes with round robin detail."
        )
        self.assertEqual(material.status_code, 201, material.get_json())
        paper = self.upload_paper(
            subject["id"],
            2024,
            ["1. Explain round robin scheduling with a time quantum. (8 marks)"],
        )
        self.assertEqual(paper.status_code, 201, paper.get_json())
        material_row = self.client.get(
            f"/api/materials/{material.get_json()['id']}"
        ).get_json()
        # Resolve the real stored paths from the database through the services.
        stored_material = material_model.get_material(material_row["id"])
        material_path = material_service.stored_path(
            stored_material["subject_id"], stored_material["stored_name"]
        )
        stored_paper = pyq_model.get_paper(paper.get_json()["id"])
        paper_path = pyq_service.stored_path(
            stored_paper["subject_id"], stored_paper["stored_name"]
        )
        self.assertTrue(material_path.exists())
        self.assertTrue(paper_path.exists())

        counts = self.counts(subject["id"])
        self.assertEqual(counts["materials"], 1)
        self.assertEqual(counts["papers"], 1)
        self.assertGreaterEqual(counts["pyqQuestions"], 1)
        self.assertGreaterEqual(counts["files"], 2)

        deleted = self.client.delete(f"/api/subjects/{subject['id']}")
        self.assertEqual(deleted.status_code, 200, deleted.get_json())
        self.assertEqual(deleted.get_json()["filesRemoved"], 2)
        self.assertFalse(material_path.exists())
        self.assertFalse(paper_path.exists())
        self.assertFalse((MATERIAL_DIR / subject["id"]).exists())
        self.assertFalse((PYQ_DIR / subject["id"]).exists())
        for table in ("study_materials", "pyq_papers", "pyq_questions"):
            row = query_one(
                f"SELECT COUNT(*) AS remaining FROM {table} WHERE subject_id = ?",
                (subject["id"],),
            )
            self.assertEqual(row["remaining"], 0, table)

    def test_delete_subject_with_question_bank_and_practice(self):
        subject = self.new_subject("Delete practice subject")
        units = syllabus_model.load_units(subject["id"])
        question = self.client.post(
            "/api/questions",
            json={
                "subjectId": subject["id"],
                "text": prompt_text("Delete this practice question"),
                "marks": 2,
                "questionType": "multiple_choice",
                "source": "manual",
                "options": ["First", "Second", "Third", "Fourth"],
                "correctOption": "B",
                "topicId": units[0]["topics"][0]["id"],
            },
        )
        self.assertEqual(question.status_code, 201, question.get_json())
        question_id = question.get_json()["id"]
        practice_set = self.client.post(
            "/api/practice-sets",
            json={"subjectId": subject["id"], "questionIds": [question_id]},
        )
        self.assertEqual(practice_set.status_code, 201, practice_set.get_json())
        set_id = practice_set.get_json()["id"]
        session = self.client.post("/api/practice-sessions", json={"setId": set_id})
        self.assertEqual(session.status_code, 201, session.get_json())
        session_id = session.get_json()["session"]["id"]
        item_id = session.get_json()["questions"][0]["id"]
        self.client.post(
            f"/api/practice-sessions/{session_id}/answers",
            json={"itemId": item_id, "selectedOption": "B"},
        )
        submitted = self.client.post(f"/api/practice-sessions/{session_id}/submit")
        self.assertEqual(submitted.status_code, 200)
        self.assertEqual(submitted.get_json()["marksObtained"], 2)

        counts = self.counts(subject["id"])
        self.assertEqual(counts["questions"], 1)
        self.assertEqual(counts["practiceSets"], 1)
        self.assertEqual(counts["practiceSessions"], 1)
        self.assertEqual(counts["answers"], 1)
        self.assertEqual(counts["results"], 1)

        deleted = self.client.delete(f"/api/subjects/{subject['id']}")
        self.assertEqual(deleted.status_code, 200, deleted.get_json())
        self.assertTrue(deleted.get_json()["ok"])
        self.assertFalse(question_model.get_question(question_id))
        self.assertFalse(question_model.get_set(set_id))
        self.assertFalse(question_model.session_row(session_id))
        self.assertFalse(question_model.result_row(session_id))
        scoped = {
            "question_bank": "SELECT COUNT(*) AS remaining FROM question_bank"
            " WHERE subject_id = ?",
            "practice_sets": "SELECT COUNT(*) AS remaining FROM practice_sets"
            " WHERE subject_id = ?",
            "practice_set_questions": "SELECT COUNT(*) AS remaining FROM"
            " practice_set_questions sq JOIN practice_sets s ON s.id = sq.set_id"
            " WHERE s.subject_id = ?",
            "practice_sessions": "SELECT COUNT(*) AS remaining FROM practice_sessions"
            " WHERE subject_id = ?",
            "practice_session_questions": "SELECT COUNT(*) AS remaining FROM"
            " practice_session_questions q JOIN practice_sessions s"
            " ON s.id = q.session_id WHERE s.subject_id = ?",
            "practice_answers": "SELECT COUNT(*) AS remaining FROM practice_answers a"
            " JOIN practice_sessions s ON s.id = a.session_id"
            " WHERE s.subject_id = ?",
            "practice_results": "SELECT COUNT(*) AS remaining FROM practice_results"
            " WHERE subject_id = ?",
        }
        for table, sql in scoped.items():
            row = query_one(sql, (subject["id"],))
            self.assertEqual(row["remaining"], 0, table)
        self.assertEqual(
            self.client.get(f"/api/practice-sessions/{session_id}").status_code, 404
        )

    def test_unrelated_subject_remains_unchanged(self):
        kept = self.new_subject("Kept subject")
        removed = self.new_subject("Removed subject")
        kept_units = syllabus_model.load_units(kept["id"])
        kept_question = self.client.post(
            "/api/questions",
            json={
                "subjectId": kept["id"],
                "text": prompt_text("Keep this question in its own subject"),
                "marks": 8,
                "source": "manual",
            },
        )
        self.assertEqual(kept_question.status_code, 201)
        kept_question_id = kept_question.get_json()["id"]

        deleted = self.client.delete(f"/api/subjects/{removed['id']}")
        self.assertEqual(deleted.status_code, 200, deleted.get_json())

        self.assertIsNotNone(subject_model.get_subject(kept["id"]))
        self.assertEqual(len(syllabus_model.load_units(kept["id"])), len(kept_units))
        self.assertIsNotNone(question_model.get_question(kept_question_id))
        self.assertEqual(self.counts(kept["id"])["units"], 2)

    def test_invalid_subject_ids(self):
        self.assertEqual(
            self.client.delete("/api/subjects/sub-does-not-exist").status_code, 404
        )
        self.assertEqual(
            self.client.get("/api/subjects/sub-does-not-exist/counts").status_code, 404
        )

    def test_missing_files_do_not_block_deletion(self):
        subject = self.new_subject("Missing file subject")
        material = self.upload_material(subject["id"], "Notes whose file disappears.")
        material_id = material.get_json()["id"]
        row = material_model.get_material(material_id)
        path = material_service.stored_path(row["subject_id"], row["stored_name"])
        path.unlink()
        self.assertFalse(path.exists())

        response = self.client.delete(f"/api/subjects/{subject['id']}")
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["filesRemoved"], 0)
        self.assertEqual(response.get_json()["filesFailed"], [])
        self.assertIsNone(subject_model.get_subject(subject["id"]))

    def test_unremovable_file_is_reported_and_database_is_clean(self):
        subject = self.new_subject("Blocked file subject")
        material = self.upload_material(subject["id"], "Notes whose file cannot go.")
        material_id = material.get_json()["id"]
        row = material_model.get_material(material_id)
        path = material_service.stored_path(row["subject_id"], row["stored_name"])
        path.unlink()
        # A directory in the file's place cannot be unlinked as a file.
        path.mkdir(parents=True)
        (path / "blocker.txt").write_text("locked", encoding="utf-8")

        response = self.client.delete(f"/api/subjects/{subject['id']}")
        self.assertEqual(response.status_code, 200, response.get_json())
        body = response.get_json()
        self.assertEqual(body["filesFailed"], [path.name])
        self.assertIn("could not be removed", body["message"])
        self.assertIsNone(subject_model.get_subject(subject["id"]))
        remaining = query_one(
            "SELECT COUNT(*) AS remaining FROM study_materials WHERE subject_id = ?",
            (subject["id"],),
        )
        self.assertEqual(remaining["remaining"], 0)

    def test_failed_deletion_keeps_the_subject(self):
        subject = self.new_subject("Failure subject")
        with patch(
            "services.subject_service.transaction", side_effect=RuntimeError("disk error")
        ):
            failed = self.client.delete(f"/api/subjects/{subject['id']}")
        self.assertEqual(failed.status_code, 500)
        self.assertEqual(failed.get_json()["error"]["code"], "server_error")
        self.assertIsNotNone(subject_model.get_subject(subject["id"]))
        self.assertEqual(len(syllabus_model.load_units(subject["id"])), 2)
        # Retrying after the failure succeeds and removes the subject completely.
        response = self.client.delete(f"/api/subjects/{subject['id']}")
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertIsNone(subject_model.get_subject(subject["id"]))

    def test_deleted_subject_stays_deleted_after_restart(self):
        subject = self.new_subject("Restart deletion subject", with_syllabus=False)
        self.assertEqual(self.client.delete(f"/api/subjects/{subject['id']}").status_code, 200)
        restarted = create_app()
        restarted.testing = True
        client = restarted.test_client()
        from auth_helpers import login
        login(client, SubjectManagementTests.test_email, SubjectManagementTests.test_password)
        self.assertEqual(client.get(f"/api/subjects/{subject['id']}").status_code, 404)
        ids = [
            item["subject"]["id"]
            for item in client.get("/api/subjects").get_json()["subjects"]
        ]
        self.assertNotIn(subject["id"], ids)

    def test_question_intelligence_still_works_for_other_subjects(self):
        kept = self.new_subject("Survives subject")
        removed = self.new_subject("Gone subject", with_syllabus=False)
        created = self.client.post(
            "/api/questions",
            json={
                "subjectId": kept["id"],
                "text": prompt_text("Survive the subject deletion"),
                "marks": 8,
                "source": "manual",
            },
        )
        self.assertEqual(created.status_code, 201)
        question_id = created.get_json()["id"]
        self.assertEqual(
            self.client.delete(f"/api/subjects/{removed['id']}").status_code, 200
        )
        self.assertEqual(
            self.client.get(f"/api/questions/{question_id}").status_code, 200
        )
        listing = self.client.get(f"/api/questions?subjectId={kept['id']}")
        self.assertEqual(listing.status_code, 200)
        self.assertIn(
            question_id, [item["id"] for item in listing.get_json()["questions"]]
        )


if __name__ == "__main__":
    unittest.main()
