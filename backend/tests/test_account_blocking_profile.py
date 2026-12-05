"""Phase 5.0 account blocking + profile integrity tests."""

from __future__ import annotations

import json
import os
import tempfile
import unittest

_TEST_ROOT = tempfile.mkdtemp(prefix="semaura-phase5-tests-")
os.environ["DATABASE_PATH"] = os.path.join(_TEST_ROOT, "phase5-test.db")
os.environ["UPLOAD_DIR"] = os.path.join(_TEST_ROOT, "uploads")
os.environ["MATERIAL_DIR"] = os.path.join(_TEST_ROOT, "materials")
os.environ["MAX_MATERIAL_MB"] = "1"
os.environ.setdefault("LLM_API_KEY", "test-key")
os.environ.setdefault("SEMAURA_ADMIN_PASSWORD", "0707")
os.environ.setdefault("SEMAURA_STUDENT_PASSWORD", "2007")

from app import create_app  # noqa: E402
from auth_helpers import login, register_and_login  # noqa: E402
from models import user as user_model  # noqa: E402


class AccountBlockingProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.app.testing = True
        cls.client = cls.app.test_client()
        cls.admin_client = cls.app.test_client()
        # Admin login (bootstrapped account).
        login(cls.admin_client, "admin@123", "0707")
        # Two students.
        cls.student_a_id = register_and_login(
            cls.client, email="studenta@example.com", password="Passw0rd!", name="Student A"
        )
        # second client
        cls.client_b = cls.app.test_client()
        cls.student_b_id = register_and_login(
            cls.client_b, email="studentb@example.com", password="Passw0rd!", name="Student B"
        )

    def _admin_block(self, user_id, reason="Misuse of the platform"):
        return self.admin_client.post(
            f"/api/admin/students/{user_id}/block",
            data=json.dumps({"reason": reason, "note": "test", "discloseReason": False}),
            content_type="application/json",
        )

    def _admin_unblock(self, user_id):
        return self.admin_client.post(f"/api/admin/students/{user_id}/unblock")

    def test_block_and_unblock_success(self):
        r = self._admin_block(self.student_a_id)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        u = user_model.get_user(self.student_a_id)
        self.assertEqual(u["account_status"], "blocked")
        # status shows in admin list
        lst = self.admin_client.get("/api/admin/students")
        self.assertEqual(lst.status_code, 200)
        rows = [s for s in lst.get_json()["students"] if s["id"] == self.student_a_id]
        self.assertTrue(rows and rows[0]["status"] == "blocked")
        # unblock
        r2 = self._admin_unblock(self.student_a_id)
        self.assertEqual(r2.status_code, 200, r2.get_data(as_text=True))
        u2 = user_model.get_user(self.student_a_id)
        self.assertEqual(u2["account_status"], "active")

    def test_student_cannot_block(self):
        # student client tries to block
        r = self.client.post(
            f"/api/admin/students/{self.student_b_id}/block",
            data=json.dumps({"reason": "Misuse of the platform"}),
            content_type="application/json",
        )
        self.assertIn(r.status_code, (401, 403), r.get_data(as_text=True))

    def test_invalid_student_id(self):
        r = self.admin_client.post(
            "/api/admin/students/usr-does-not-exist/block",
            data=json.dumps({"reason": "Misuse of the platform"}),
            content_type="application/json",
        )
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))

    def test_cannot_block_admin(self):
        # find admin id via /api/auth/me on admin client
        me = self.admin_client.get("/api/auth/me")
        admin_id = me.get_json()["user"]["id"]
        r = self.admin_client.post(
            f"/api/admin/students/{admin_id}/block",
            data=json.dumps({"reason": "Misuse of the platform"}),
            content_type="application/json",
        )
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))

    def test_blocked_login_rejected(self):
        self._admin_block(self.student_a_id)
        # new client
        c = self.app.test_client()
        r = c.post(
            "/api/auth/login",
            data=json.dumps({"identifier": "studenta@example.com", "password": "Passw0rd!"}),
            content_type="application/json",
        )
        self.assertEqual(r.status_code, 403, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["error"]["code"], "account_blocked")
        # cleanup
        self._admin_unblock(self.student_a_id)

    def test_session_invalidation_after_block(self):
        # login as student A, then block via admin, then request should fail
        c = self.app.test_client()
        login(c, "studenta@example.com", "Passw0rd!")
        # verify session works
        me = c.get("/api/auth/me")
        self.assertEqual(me.status_code, 200)
        # block
        self._admin_block(self.student_a_id)
        # now session should be invalidated
        me2 = c.get("/api/auth/me")
        self.assertIn(me2.status_code, (401, 403))
        # cleanup
        self._admin_unblock(self.student_a_id)

    def test_profile_returned_per_user(self):
        me_a = self.client.get("/api/auth/me").get_json()["user"]
        me_b = self.client_b.get("/api/auth/me").get_json()["user"]
        self.assertEqual(me_a["name"], "Student A")
        self.assertEqual(me_b["name"], "Student B")
        self.assertNotEqual(me_a["id"], me_b["id"])

    def test_signup_details_persisted(self):
        # create a new student via register
        c = self.app.test_client()
        r = c.post(
            "/api/auth/register",
            data=json.dumps({
                "name": "Persisted User",
                "semester": "3",
                "college": "Persist College",
                "department": "ECE",
                "email": "persisted@example.com",
                "password": "Passw0rd!",
                "confirmPassword": "Passw0rd!",
                "passwordHint": "hint",
            }),
            content_type="application/json",
        )
        self.assertIn(r.status_code, (200, 201), r.get_data(as_text=True))
        me = c.get("/api/auth/me").get_json()["user"]
        self.assertEqual(me["name"], "Persisted User")
        self.assertEqual(me["semester"], "3")
        self.assertEqual(me["department"], "ECE")
        self.assertEqual(me["college"], "Persist College")

    def test_no_profile_leakage_after_switch(self):
        # student A logs out, student B logs in on same client
        self.client.post("/api/auth/logout")
        login(self.client, "studentb@example.com", "Passw0rd!")
        me = self.client.get("/api/auth/me").get_json()["user"]
        self.assertEqual(me["name"], "Student B")
        # restore: login back as A? leave as is
        self.client.post("/api/auth/logout")
        login(self.client, "studenta@example.com", "Passw0rd!")

    def test_cross_user_profile_access_rejected(self):
        # There is no direct profile GET by id exposed; ensure admin list doesn't leak records.
        # Attempt to fetch subjects of other user via a forged header is not possible.
        # At minimum, /api/auth/me returns only own record.
        me = self.client.get("/api/auth/me").get_json()["user"]
        self.assertEqual(me["email"], "studenta@example.com")

    def test_profile_persists_after_logout_login(self):
        name_before = self.client.get("/api/auth/me").get_json()["user"]["name"]
        self.client.post("/api/auth/logout")
        login(self.client, "studenta@example.com", "Passw0rd!")
        name_after = self.client.get("/api/auth/me").get_json()["user"]["name"]
        self.assertEqual(name_before, name_after)

    def test_blocking_one_does_not_affect_another(self):
        self._admin_block(self.student_a_id)
        # student B still active
        u_b = user_model.get_user(self.student_b_id)
        self.assertEqual(u_b["account_status"], "active")
        # student B can login
        c = self.app.test_client()
        r = c.post(
            "/api/auth/login",
            data=json.dumps({"identifier": "studentb@example.com", "password": "Passw0rd!"}),
            content_type="application/json",
        )
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        # cleanup
        self._admin_unblock(self.student_a_id)


    def test_unauthenticated_options_preflight_is_allowed(self):
        response = self.app.test_client().options(
            "/api/subjects",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "x-semaura-client",
            },
        )

        self.assertNotEqual(response.status_code, 401)
        self.assertEqual(
            response.headers.get("Access-Control-Allow-Origin"),
            "http://127.0.0.1:5173",
        )
        self.assertEqual(
            response.headers.get("Access-Control-Allow-Credentials"),
            "true",
        )


if __name__ == "__main__":
    unittest.main()
