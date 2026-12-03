"""Phase 3 tutor-engine tests.

Most tests use a patched ``services.ai_service._post_chat`` that returns canned
JSON. That is a mock provider: it proves routing, context building, validation
and persistence, not the quality of a real model. The opt-in
``LiveProviderTests`` call the configured provider and are skipped unless a real
``LLM_API_KEY`` is present and ``SEMAURA_LIVE_AI_TEST=1`` is set.

Run from the backend directory:

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest.mock import patch

_TEST_ROOT = tempfile.mkdtemp(prefix="semaura-tutor-tests-")
LIVE_KEY = os.environ.get("LLM_API_KEY") or os.environ.get("OPENAI_API_KEY") or ""

os.environ["DATABASE_PATH"] = os.path.join(_TEST_ROOT, "tutor-test.db")
os.environ["UPLOAD_DIR"] = os.path.join(_TEST_ROOT, "uploads")
os.environ.setdefault("LLM_API_KEY", "test-key")
os.environ.setdefault("LLM_BASE_URL", "http://127.0.0.1:9/v1")
os.environ.setdefault("LLM_MODEL", "test-model")
os.environ.setdefault("AI_CACHE_ENABLED", "true")

from app import create_app  # noqa: E402
from errors import AiRateLimited, AiTimeout  # noqa: E402
from auth_helpers import register_and_login  # noqa: E402
from models import subject as subject_model  # noqa: E402
from models import syllabus as syllabus_model  # noqa: E402
from services import ai_service  # noqa: E402

CLIENT_A = {"X-SEMAURA-CLIENT": "test-client-aaa-0001"}
CLIENT_B = {"X-SEMAURA-CLIENT": "test-client-bbb-0002"}

UNIT_A = [
    {
        "unit_number": 1,
        "unit_title": "Foundations",
        "topics": [
            {"name": "A* Search", "subtopics": ["Heuristic function", "Admissibility"]},
            {"name": "Breadth-First Search", "subtopics": ["Queue", "Completeness"]},
        ],
    },
    {
        "unit_number": 2,
        "unit_title": "Learning",
        "topics": [{"name": "Q-Learning", "subtopics": ["Reward", "Policy"]}],
    },
]

UNIT_B = [
    {
        "unit_number": 1,
        "unit_title": "Relational design",
        "topics": [{"name": "Normalization", "subtopics": ["Functional dependency"]}],
    }
]


def _fake_post_chat(payload, use_format=True):  # noqa: ANN001
    prompt = payload["messages"][-1]["content"]
    if "practice questions" in prompt:
        return json.dumps(
            {
                "title": "Practice set",
                "groups": [
                    {
                        "marks": "2 Marks",
                        "items": [
                            {"question": "Define A* search.", "why": "Checks the definition."},
                        ],
                    },
                    {
                        "marks": "16 Marks",
                        "items": [
                            {"question": "Evaluate A* search.", "why": "Checks evaluation."},
                        ],
                    },
                ],
                "warnings": ["Mock provider practice."],
            }
        )
    return json.dumps(
        {
            "title": "Model answer",
            "sections": [
                {
                    "heading": "Definition",
                    "blocks": [{"kind": "text", "text": "A* is a best-first search."}],
                },
                {
                    "heading": "Explanation",
                    "blocks": [
                        {"kind": "list", "items": ["Uses f(n) = g(n) + h(n)."]},
                        {"kind": "equation", "lines": ["f(n) = g(n) + h(n)"]},
                    ],
                },
            ],
            "warnings": ["Mock provider answer."],
        }
    )


_TEST_USER_ID = None

def _make_subject(name: str, code: str, discipline: str, units: list[dict]) -> dict:
    subject = subject_model.create_subject(
        name=name,
        code=code,
        semester="Semester 5",
        discipline=discipline,
        user_id=_TEST_USER_ID,
    )
    document = syllabus_model.create_document(
        subject_id=subject["id"],
        filename=f"{code.lower()}.pdf",
        stored_name=f"{subject['id']}.pdf",
        size=1200,
        sha256=f"test-sha-{subject['id']}",
        page_count=1,
    )
    syllabus_model.update_document(
        document["id"],
        status="ready",
        parser="heuristic",
        message="Syllabus ready.",
        requires_verification=0,
    )
    syllabus_model.replace_units(subject["id"], document["id"], units)
    payload = syllabus_model.subject_payload(subject["id"])
    assert payload is not None
    return payload


class TutorEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = create_app()
        cls.app.config.update(TESTING=True)
        cls.client = cls.app.test_client()
        cls.test_email = "tutor@example.com"
        cls.test_password = "Passw0rd!"
        cls.user_id = register_and_login(cls.client, email=cls.test_email, password=cls.test_password)
        global _TEST_USER_ID
        _TEST_USER_ID = cls.user_id

        cls.foreign_client = create_app().test_client()
        cls.foreign_email = "foreign@example.com"
        cls.foreign_password = "Passw0rd!"
        register_and_login(cls.foreign_client, email=cls.foreign_email, password=cls.foreign_password)

        cls.subject_a = _make_subject(
            "Artificial Intelligence", "AI401", "algorithms", UNIT_A
        )
        cls.subject_b = _make_subject(
            "Database Systems", "CS303", "data", UNIT_B
        )

        cls.subject_a_id = cls.subject_a["subject"]["id"]
        cls.subject_b_id = cls.subject_b["subject"]["id"]
        cls.unit_a_id = cls.subject_a["units"][0]["id"]
        cls.topic_a_id = cls.subject_a["units"][0]["topics"][0]["id"]
        cls.topic_b_id = cls.subject_b["units"][0]["topics"][0]["id"]

    def _post_study(self, path: str, body: dict, headers: dict | None = None):
        return self.client.post(path, json=body, headers=headers or {})

    def test_concept_explanation(self) -> None:
        with patch.object(ai_service, "_post_chat", side_effect=_fake_post_chat):
            response = self._post_study(
                "/api/study/explain",
                {"subjectId": self.subject_a_id, "topicId": self.topic_a_id},
            )
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        data = response.get_json()
        self.assertEqual(data["mode"], "explain")
        self.assertEqual(data["topicTitle"], "A* Search")
        self.assertGreaterEqual(len(data["sections"]), 2)
        self.assertEqual(data["sourceType"], "general_ai_knowledge")
        self.assertTrue(
            any("general educational knowledge" in warning for warning in data["warnings"])
        )

        with patch.object(ai_service, "_post_chat", side_effect=_fake_post_chat):
            again = self._post_study(
                "/api/study/explain",
                {"subjectId": self.subject_a_id, "topicId": self.topic_a_id},
            )
        self.assertTrue(again.get_json()["cached"], "A second identical request should hit the cache")

    def test_mark_answers(self) -> None:
        for marks in (2, 8, 16):
            with self.subTest(marks=marks):
                with patch.object(ai_service, "_post_chat", side_effect=_fake_post_chat):
                    response = self._post_study(
                        "/api/study/answer",
                        {
                            "subjectId": self.subject_a_id,
                            "topicId": self.topic_a_id,
                            "marks": marks,
                            "regenerate": True,
                        },
                    )
                self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
                data = response.get_json()
                self.assertEqual(data["mode"], f"{marks}_mark")
                self.assertTrue(data["sections"])

    def test_unlisted_marks_rejected(self) -> None:
        response = self._post_study(
            "/api/study/answer",
            {"subjectId": self.subject_a_id, "topicId": self.topic_a_id, "marks": 4},
        )
        self.assertGreaterEqual(response.status_code, 400)
        self.assertLess(response.status_code, 500)

    def test_important_questions_group_marks(self) -> None:
        with patch.object(ai_service, "_post_chat", side_effect=_fake_post_chat):
            response = self._post_study(
                "/api/study/questions",
                {
                    "subjectId": self.subject_a_id,
                    "unitId": self.unit_a_id,
                    "regenerate": True,
                },
            )
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        data = response.get_json()
        self.assertEqual(data["mode"], "questions")
        self.assertEqual(data["unitTitle"], "Foundations")
        kinds = [
            block["kind"]
            for section in data["sections"]
            for block in section["blocks"]
        ]
        self.assertIn("questionSet", kinds)
        self.assertTrue(any("not predictions" in warning for warning in data["warnings"]))

    def test_last_minute_revision(self) -> None:
        with patch.object(ai_service, "_post_chat", side_effect=_fake_post_chat):
            response = self._post_study(
                "/api/study/revision",
                {"subjectId": self.subject_a_id, "topicId": self.topic_a_id},
            )
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        data = response.get_json()
        self.assertEqual(data["mode"], "revision")
        self.assertTrue(data["sections"])
        self.assertTrue(
            any("compressed revision sheet" in warning for warning in data["warnings"])
        )

    def test_follow_up_chat_and_refresh(self) -> None:
        with patch.object(ai_service, "_post_chat", side_effect=_fake_post_chat):
            created = self._post_study(
                "/api/chat/sessions",
                {"subjectId": self.subject_a_id, "topicId": self.topic_a_id},
                CLIENT_A,
            )
            self.assertEqual(created.status_code, 201, created.get_data(as_text=True))
            session_id = created.get_json()["session"]["id"]

            sent = self._post_study(
                f"/api/chat/sessions/{session_id}/messages",
                {"message": "Explain this in simpler words."},
                CLIENT_A,
            )
            self.assertEqual(sent.status_code, 200, sent.get_data(as_text=True))
            data = sent.get_json()
            self.assertEqual([message["role"] for message in data["messages"]], ["user", "assistant"])
            self.assertTrue(data["messages"][1]["sections"])

        # Simulate a page refresh with a fresh browser client and the same owner.
        refreshed = self.app.test_client()
        from auth_helpers import login
        login(refreshed, TutorEngineTests.test_email, TutorEngineTests.test_password)
        loaded = refreshed.get(f"/api/chat/sessions/{session_id}", headers=CLIENT_A)
        self.assertEqual(loaded.status_code, 200)
        self.assertEqual(len(loaded.get_json()["messages"]), 2)

        listed = refreshed.get(
            f"/api/chat/sessions?subjectId={self.subject_a_id}&topicId={self.topic_a_id}",
            headers=CLIENT_A,
        )
        self.assertEqual(listed.status_code, 200)
        titles = [item["id"] for item in listed.get_json()["sessions"]]
        self.assertIn(session_id, titles)

    def test_chat_ownership_and_subject_isolation(self) -> None:
        with patch.object(ai_service, "_post_chat", side_effect=_fake_post_chat):
            created = self._post_study(
                "/api/chat/sessions",
                {"subjectId": self.subject_b_id, "topicId": self.topic_b_id},
                CLIENT_A,
            )
            session_b = created.get_json()["session"]
            self._post_study(
                f"/api/chat/sessions/{session_b['id']}/messages",
                {"message": "Give me an example."},
                CLIENT_A,
            )

        # Another browser must not read the conversation.
        foreign = self.foreign_client.get(f"/api/chat/sessions/{session_b['id']}", headers=CLIENT_B)
        self.assertEqual(foreign.status_code, 404)

        with patch.object(ai_service, "_post_chat", side_effect=_fake_post_chat):
            created_a = self._post_study(
                "/api/chat/sessions",
                {"subjectId": self.subject_a_id, "topicId": self.topic_a_id},
                CLIENT_A,
            )
        session_a = created_a.get_json()["session"]
        self.assertEqual(session_a["subjectId"], self.subject_a_id)
        loaded_a = self.client.get(f"/api/chat/sessions/{session_a['id']}", headers=CLIENT_A)
        self.assertEqual(loaded_a.get_json()["messages"], [])
        self.assertEqual(session_a["topicId"], self.topic_a_id)

    def test_invalid_topic(self) -> None:
        response = self._post_study(
            "/api/study/explain",
            {"subjectId": self.subject_a_id, "topicId": "topic-missing"},
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.get_json()["error"]["code"], "not_found")

    def test_missing_api_key(self) -> None:
        original = ai_service.LLM_API_KEY
        ai_service.LLM_API_KEY = ""
        try:
            response = self._post_study(
                "/api/study/explain",
                {
                    "subjectId": self.subject_a_id,
                    "topicId": self.topic_a_id,
                    "regenerate": True,
                },
            )
        finally:
            ai_service.LLM_API_KEY = original
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["error"]["code"], "ai_not_configured")
        self.assertIn("LLM_API_KEY", response.get_json()["error"]["message"])

    def test_provider_timeout(self) -> None:
        with patch.object(ai_service, "_post_chat", side_effect=AiTimeout("slow provider")):
            response = self._post_study(
                "/api/study/revision",
                {
                    "subjectId": self.subject_a_id,
                    "topicId": self.topic_a_id,
                    "regenerate": True,
                },
            )
        self.assertEqual(response.status_code, 504)
        self.assertEqual(response.get_json()["error"]["code"], "ai_timeout")

    def test_provider_rate_limit(self) -> None:
        with patch.object(ai_service.time, "sleep", return_value=None), patch.object(
            ai_service, "_post_chat", side_effect=AiRateLimited("rate limited")
        ):
            response = self._post_study(
                "/api/study/answer",
                {
                    "subjectId": self.subject_a_id,
                    "topicId": self.topic_a_id,
                    "marks": 8,
                    "regenerate": True,
                },
            )
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.get_json()["error"]["code"], "ai_rate_limited")

    def test_malformed_provider_response(self) -> None:
        with patch.object(ai_service, "_post_chat", return_value="this is not JSON"):
            response = self._post_study(
                "/api/study/explain",
                {
                    "subjectId": self.subject_a_id,
                    "topicId": self.topic_a_id,
                    "regenerate": True,
                },
            )
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.get_json()["error"]["code"], "ai_malformed_response")

    def test_save_and_scope_saved_answers(self) -> None:
        payload = {
            "subjectId": self.subject_a_id,
            "topicId": self.topic_a_id,
            "mode": "8_mark",
            "title": "Saved model answer",
            "sections": [
                {
                    "heading": "Definition",
                    "blocks": [{"kind": "text", "text": "Saved text."}],
                }
            ],
            "sourceType": "general_ai_knowledge",
            "warnings": ["Saved with a warning."],
        }
        saved = self._post_study("/api/study/saved", payload, CLIENT_A)
        self.assertEqual(saved.status_code, 201, saved.get_data(as_text=True))
        saved_id = saved.get_json()["id"]

        listed = self.client.get(
            f"/api/study/saved?subjectId={self.subject_a_id}", headers=CLIENT_A
        )
        self.assertEqual(listed.status_code, 200)
        self.assertEqual([item["id"] for item in listed.get_json()["answers"]], [saved_id])

        foreign = self.foreign_client.get(
            f"/api/study/saved?subjectId={self.subject_a_id}", headers=CLIENT_B
        )
        self.assertEqual(foreign.status_code, 404)

        deleted = self.client.delete(f"/api/study/saved/{saved_id}", headers=CLIENT_A)
        self.assertEqual(deleted.status_code, 200)
        gone = self.client.delete(f"/api/study/saved/{saved_id}", headers=CLIENT_A)
        self.assertEqual(gone.status_code, 404)


@unittest.skipUnless(
    LIVE_KEY and os.environ.get("SEMAURA_LIVE_AI_TEST") == "1",
    "Set LLM_API_KEY and SEMAURA_LIVE_AI_TEST=1 to run real provider tests.",
)
class LiveProviderTests(unittest.TestCase):
    """Optional real-provider check. These calls spend the configured key."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = create_app()
        cls.app.config.update(TESTING=True)
        cls.client = cls.app.test_client()
        cls.subject = _make_subject("Live Test", "LT101", "algorithms", UNIT_A[:1])
        cls.subject_id = cls.subject["subject"]["id"]
        cls.topic_id = cls.subject["units"][0]["topics"][0]["id"]

    def test_real_two_mark_answer(self) -> None:
        response = self.client.post(
            "/api/study/answer",
            json={
                "subjectId": self.subject_id,
                "topicId": self.topic_id,
                "marks": 2,
                "regenerate": True,
            },
        )
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        data = response.get_json()
        self.assertEqual(data["mode"], "2_mark")
        self.assertTrue(data["sections"])


if __name__ == "__main__":
    unittest.main()
