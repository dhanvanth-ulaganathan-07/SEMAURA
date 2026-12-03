"""Initial account bootstrap configuration tests."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from errors import ConfigurationError


class AuthBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="semaura-bootstrap-tests-")
        self.db_path = Path(self.root) / "bootstrap.db"
        self._saved_env = {}
        for key in (
            "DATABASE_PATH",
            "UPLOAD_DIR",
            "SEMAURA_ADMIN_PASSWORD",
            "SEMAURA_STUDENT_PASSWORD",
            "SEMAURA_ADMIN_IDENTIFIER",
            "SEMAURA_STUDENT_EMAIL",
        ):
            self._saved_env[key] = os.environ.get(key)
        os.environ["DATABASE_PATH"] = str(self.db_path)
        os.environ["UPLOAD_DIR"] = str(Path(self.root) / "uploads")
        os.environ["SEMAURA_ADMIN_IDENTIFIER"] = "admin@123"
        os.environ["SEMAURA_STUDENT_EMAIL"] = "student@example.com"

        import config
        import database.db

        self._saved_db_path = database.db.DATABASE_PATH
        self._saved_config_path = getattr(config, "DATABASE_PATH", None)
        database.db.DATABASE_PATH = self.db_path
        config.DATABASE_PATH = self.db_path

    def tearDown(self):
        import config
        import database.db

        database.db.DATABASE_PATH = self._saved_db_path
        if self._saved_config_path is not None:
            config.DATABASE_PATH = self._saved_config_path
        for key, value in self._saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _init_db(self):
        from database.db import init_db

        init_db()

    def test_missing_admin_password_fails_safely(self):
        os.environ.pop("SEMAURA_ADMIN_PASSWORD", None)
        os.environ["SEMAURA_STUDENT_PASSWORD"] = "StudentPass1"

        from services import auth_service

        self._init_db()
        with self.assertRaises(ConfigurationError) as ctx:
            auth_service.bootstrap()
        self.assertIn("SEMAURA_ADMIN_PASSWORD", str(ctx.exception))
        # No account created with a default/empty password.
        from models import user as user_model

        self.assertIsNone(user_model.get_user_by_identifier("admin@123"))

    def test_missing_student_password_fails_safely(self):
        os.environ["SEMAURA_ADMIN_PASSWORD"] = "AdminPass1"
        os.environ.pop("SEMAURA_STUDENT_PASSWORD", None)

        from services import auth_service

        self._init_db()
        with self.assertRaises(ConfigurationError) as ctx:
            auth_service.bootstrap()
        self.assertIn("SEMAURA_STUDENT_PASSWORD", str(ctx.exception))
        from models import user as user_model

        self.assertIsNone(user_model.get_user_by_email("student@example.com"))

    def test_existing_accounts_are_not_overwritten(self):
        os.environ["SEMAURA_ADMIN_PASSWORD"] = "FirstAdminPass1"
        os.environ["SEMAURA_STUDENT_PASSWORD"] = "FirstStudentPass1"

        from services import auth_service

        self._init_db()
        auth_service.bootstrap()

        from models import user as user_model
        from werkzeug.security import check_password_hash

        admin_before = user_model.get_user_by_identifier("admin@123")
        student_before = user_model.get_user_by_email("student@example.com")
        self.assertIsNotNone(admin_before)
        self.assertIsNotNone(student_before)
        admin_hash_before = admin_before["password_hash"]
        student_hash_before = student_before["password_hash"]

        # Rotate the configured passwords; bootstrap must not touch existing rows.
        os.environ["SEMAURA_ADMIN_PASSWORD"] = "ChangedAdminPass9"
        os.environ["SEMAURA_STUDENT_PASSWORD"] = "ChangedStudentPass9"
        auth_service.bootstrap()

        admin_after = user_model.get_user_by_identifier("admin@123")
        student_after = user_model.get_user_by_email("student@example.com")
        self.assertEqual(admin_after["password_hash"], admin_hash_before)
        self.assertEqual(student_after["password_hash"], student_hash_before)
        self.assertTrue(check_password_hash(admin_after["password_hash"], "FirstAdminPass1"))
        self.assertFalse(check_password_hash(admin_after["password_hash"], "ChangedAdminPass9"))
        self.assertTrue(check_password_hash(student_after["password_hash"], "FirstStudentPass1"))
        self.assertFalse(check_password_hash(student_after["password_hash"], "ChangedStudentPass9"))

    def test_password_not_in_error_message(self):
        os.environ.pop("SEMAURA_ADMIN_PASSWORD", None)
        os.environ["SEMAURA_STUDENT_PASSWORD"] = "StudentPass1"

        from services import auth_service

        self._init_db()
        try:
            auth_service.bootstrap()
        except ConfigurationError as exc:
            message = str(exc)
        else:
            self.fail("expected ConfigurationError")
        self.assertNotIn("StudentPass1", message)


if __name__ == "__main__":
    unittest.main()
