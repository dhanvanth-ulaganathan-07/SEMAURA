"""Phase 4.1 study material tests.

Everything here runs against the real local extractors: PyMuPDF for PDF,
python-docx for DOCX and the UTF-8 decode path for TXT. No AI provider is
called. Run from the backend directory:

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import io
import os
import tempfile
import unittest

_TEST_ROOT = tempfile.mkdtemp(prefix="semaura-materials-tests-")

os.environ["DATABASE_PATH"] = os.path.join(_TEST_ROOT, "materials-test.db")
os.environ["UPLOAD_DIR"] = os.path.join(_TEST_ROOT, "uploads")
os.environ["MATERIAL_DIR"] = os.path.join(_TEST_ROOT, "materials")
os.environ["MAX_MATERIAL_MB"] = "1"
os.environ.setdefault("LLM_API_KEY", "test-key")

from app import create_app  # noqa: E402
from auth_helpers import register_and_login  # noqa: E402
from models import material as material_model  # noqa: E402
from models import subject as subject_model  # noqa: E402
from models import syllabus as syllabus_model  # noqa: E402
from services import material_service  # noqa: E402

try:  # python-docx is optional in a bare environment
    import docx
    HAVE_DOCX = True
except ImportError:  # pragma: no cover - reported as a skipped DOCX test
    docx = None
    HAVE_DOCX = False

PDF_TEXT = "Operating systems schedule processes with ready queues and priorities."


def pdf_bytes(text: str = PDF_TEXT) -> bytes:
    import fitz

    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    data = document.tobytes()
    document.close()
    return data


def docx_bytes(text: str) -> bytes:
    document = docx.Document()
    document.add_heading("Unit notes", level=1)
    document.add_paragraph(text)
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Term"
    table.cell(0, 1).text = "Meaning"
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


class StudyMaterialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.app.testing = True
        cls.client = cls.app.test_client()
        cls.test_email = "materials@example.com"
        cls.test_password = "Passw0rd!"
        cls.user_id = register_and_login(
            cls.client, email=cls.test_email, password=cls.test_password
        )

        cls.subject_a = subject_model.create_subject(
            name="Operating Systems", code="CS 402", user_id=cls.user_id
        )
        cls.subject_b = subject_model.create_subject(
            name="Database Systems", code="CS 403", user_id=cls.user_id
        )

        cls.document_a = syllabus_model.create_document(
            subject_id=cls.subject_a["id"],
            filename="syllabus-os.pdf",
            stored_name="seed-os.pdf",
            size=1024,
            sha256="seed-sha-os",
        )
        units_a = syllabus_model.replace_units(
            cls.subject_a["id"],
            cls.document_a["id"],
            [
                {
                    "unit_number": 1,
                    "unit_title": "Process management",
                    "topics": [{"name": "Scheduling", "subtopics": ["Round robin"]}],
                }
            ],
        )
        cls.unit_a = units_a[0]["id"]

        cls.document_b = syllabus_model.create_document(
            subject_id=cls.subject_b["id"],
            filename="syllabus-db.pdf",
            stored_name="seed-db.pdf",
            size=1024,
            sha256="seed-sha-db",
        )
        units_b = syllabus_model.replace_units(
            cls.subject_b["id"],
            cls.document_b["id"],
            [
                {
                    "unit_number": 1,
                    "unit_title": "Relational design",
                    "topics": [{"name": "Normalization", "subtopics": []}],
                }
            ],
        )
        cls.unit_b = units_b[0]["id"]

    def upload(
        self,
        data: bytes,
        filename: str,
        *,
        subject_id: str | None = None,
        unit_id: str | None = None,
        content_type: str | None = None,
    ):
        form: dict[str, object] = {"subject_id": subject_id or self.subject_a["id"]}
        if unit_id:
            form["unit_id"] = unit_id
        if content_type:
            form["file"] = (io.BytesIO(data), filename, content_type)
        else:
            form["file"] = (io.BytesIO(data), filename)
        return self.client.post(
            "/api/materials", data=form, content_type="multipart/form-data"
        )

    # ------------------------------------------------------------------ upload

    def test_pdf_upload_extracts_text(self):
        response = self.upload(pdf_bytes(), "lecture-1.pdf")
        self.assertEqual(response.status_code, 201, response.get_json())
        body = response.get_json()
        self.assertEqual(body["status"], "ready")
        self.assertEqual(body["fileType"], "pdf")
        self.assertEqual(body["name"], "lecture-1.pdf")
        self.assertEqual(body["subjectId"], self.subject_a["id"])
        self.assertEqual(body["subjectName"], "Operating Systems")
        self.assertEqual(body["pageCount"], 1)
        self.assertIn("Operating systems schedule processes", body["preview"])
        self.assertGreater(body["textChars"], 20)
        self.assertIsNone(body["error"])
        self.assertIsNone(body["unitId"])

    @unittest.skipUnless(HAVE_DOCX, "python-docx is not installed")
    def test_docx_upload_extracts_paragraphs_and_tables(self):
        response = self.upload(
            docx_bytes("Process scheduling keeps the CPU busy."),
            "scheduling-notes.docx",
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        body = response.get_json()
        self.assertEqual(body["status"], "ready")
        self.assertEqual(body["fileType"], "docx")
        self.assertIn("Process scheduling keeps the CPU busy.", body["preview"])
        self.assertIn("Term | Meaning", body["preview"])
        self.assertIsNone(body["pageCount"])

    def test_txt_upload_decodes_utf8(self):
        text = "Dijkstra finds the shortest path in a weighted graph."
        response = self.upload(text.encode("utf-8"), "shortest-path.txt")
        self.assertEqual(response.status_code, 201, response.get_json())
        body = response.get_json()
        self.assertEqual(body["status"], "ready")
        self.assertEqual(body["fileType"], "txt")
        self.assertIn("Dijkstra finds the shortest path", body["preview"])

    def test_txt_upload_falls_back_for_non_utf8(self):
        response = self.upload(
            "Café résumé notes".encode("cp1252"), "accented-notes.txt"
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        body = response.get_json()
        self.assertEqual(body["status"], "ready")
        self.assertIn("Café", body["preview"])
        self.assertTrue(any("UTF-8" in warning for warning in body["warnings"]))

    def test_invalid_files_are_rejected(self):
        executable = self.upload(b"MZ\x90\x00binary", "notes.exe")
        self.assertEqual(executable.status_code, 422)
        self.assertEqual(
            executable.get_json()["error"]["code"], "unsupported_document_format"
        )

        wrong_mime = self.upload(
            pdf_bytes(), "notes.pdf", content_type="image/png"
        )
        self.assertEqual(wrong_mime.status_code, 422)
        self.assertEqual(
            wrong_mime.get_json()["error"]["code"], "unsupported_document_format"
        )

        fake_pdf = self.upload(b"not a pdf at all", "fake.pdf")
        self.assertEqual(fake_pdf.status_code, 422)
        self.assertEqual(
            fake_pdf.get_json()["error"]["code"], "unsupported_document_format"
        )

    def test_oversized_upload_is_rejected(self):
        response = self.upload(b"a" * (1024 * 1024 + 4096), "huge.txt")
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.get_json()["error"]["code"], "file_too_large")

    def test_empty_upload_is_rejected(self):
        response = self.upload(b"", "blank.txt")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"]["code"], "validation_error")

    def test_empty_text_is_kept_as_failed_document(self):
        response = self.upload(b"   \n\n\t  ", "empty-notes.txt")
        self.assertEqual(response.status_code, 201, response.get_json())
        body = response.get_json()
        self.assertEqual(body["status"], "failed")
        self.assertEqual(body["error"]["code"], "empty_document")
        self.assertEqual(body["textChars"], 0)

        stored = material_model.get_material(body["id"])
        self.assertIsNotNone(stored)
        path = material_service.stored_path(
            stored["subject_id"], stored["stored_name"]
        )
        self.assertTrue(path.exists())

        deleted = self.client.delete(f"/api/materials/{body['id']}")
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(path.exists())

    def test_duplicate_filenames_get_separate_storage(self):
        first = self.upload(b"first revision of the notes", "shared-notes.txt")
        second = self.upload(b"second revision of the notes", "shared-notes.txt")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        body_a = first.get_json()
        body_b = second.get_json()
        self.assertEqual(body_a["name"], "shared-notes.txt")
        self.assertEqual(body_b["name"], "shared-notes.txt")
        self.assertNotEqual(body_a["id"], body_b["id"])
        row_a = material_model.get_material(body_a["id"])
        row_b = material_model.get_material(body_b["id"])
        self.assertNotEqual(row_a["stored_name"], row_b["stored_name"])
        self.assertIn("first revision", body_a["preview"])
        self.assertIn("second revision", body_b["preview"])

    def test_upload_filename_cannot_escape_the_folder(self):
        response = self.upload(b"safe notes", "../../evil.txt")
        self.assertEqual(response.status_code, 201, response.get_json())
        body = response.get_json()
        self.assertEqual(body["name"], "evil.txt")
        row = material_model.get_material(body["id"])
        path = material_service.stored_path(row["subject_id"], row["stored_name"])
        self.assertTrue(path.exists())
        self.assertTrue(
            str(path).startswith(str(material_service.MATERIAL_DIR.resolve()))
        )

    # --------------------------------------------------------- associations

    def test_subject_and_unit_association(self):
        with_unit = self.upload(
            b"Round robin scheduling notes", "round-robin.txt", unit_id=self.unit_a
        )
        self.assertEqual(with_unit.status_code, 201, with_unit.get_json())
        body = with_unit.get_json()
        self.assertEqual(body["unitId"], self.unit_a)
        self.assertEqual(body["unitNumber"], 1)
        self.assertEqual(body["unitTitle"], "Process management")

        foreign_unit = self.upload(
            b"Normalization notes", "normalization.txt", unit_id=self.unit_b
        )
        self.assertEqual(foreign_unit.status_code, 400)
        self.assertEqual(
            foreign_unit.get_json()["error"]["code"], "validation_error"
        )

        missing_subject = self.upload(
            b"Orphan notes", "orphan.txt", subject_id="sub-does-not-exist"
        )
        self.assertEqual(missing_subject.status_code, 404)

        missing_subject_field = self.client.post(
            "/api/materials",
            data={"file": (io.BytesIO(b"notes"), "notes.txt")},
            content_type="multipart/form-data",
        )
        self.assertEqual(missing_subject_field.status_code, 400)

    # ------------------------------------------------------- search/filters

    def test_search_and_filters(self):
        graph = self.upload(
            pdf_bytes("Dijkstra and Bellman-Ford compute shortest paths."),
            "graph-algorithms.pdf",
            subject_id=self.subject_b["id"],
        )
        self.assertEqual(graph.status_code, 201)
        database = self.upload(
            "Functional dependency drives normalization.".encode("utf-8"),
            "normalization-notes.txt",
            subject_id=self.subject_b["id"],
        )
        self.assertEqual(database.status_code, 201)

        by_text = self.client.get("/api/materials?query=Bellman")
        self.assertEqual(by_text.status_code, 200)
        names = [item["name"] for item in by_text.get_json()["materials"]]
        self.assertIn("graph-algorithms.pdf", names)
        self.assertNotIn("normalization-notes.txt", names)

        by_type = self.client.get("/api/materials?fileType=txt")
        self.assertEqual(by_type.status_code, 200)
        self.assertTrue(by_type.get_json()["materials"])
        self.assertTrue(
            all(item["fileType"] == "txt" for item in by_type.get_json()["materials"])
        )

        by_subject = self.client.get(
            f"/api/materials?subjectId={self.subject_b['id']}"
        )
        self.assertEqual(by_subject.status_code, 200)
        self.assertTrue(
            all(
                item["subjectId"] == self.subject_b["id"]
                for item in by_subject.get_json()["materials"]
            )
        )

        bad_type = self.client.get("/api/materials?fileType=exe")
        self.assertEqual(bad_type.status_code, 400)

    # --------------------------------------------------------------- preview

    def test_preview_windows_return_more(self):
        text = "Queue scheduling. " * 900
        created = self.upload(text.encode("utf-8"), "long-notes.txt")
        self.assertEqual(created.status_code, 201, created.get_json())
        material_id = created.get_json()["id"]

        first = self.client.get(f"/api/materials/{material_id}/preview?limit=600")
        self.assertEqual(first.status_code, 200)
        body = first.get_json()
        self.assertEqual(len(body["text"]), 600)
        self.assertTrue(body["hasMore"])
        self.assertEqual(body["nextOffset"], 600)
        self.assertGreater(body["totalChars"], 600)

        second = self.client.get(
            f"/api/materials/{material_id}/preview?offset={body['nextOffset']}&limit=600"
        )
        self.assertEqual(second.status_code, 200)
        self.assertNotEqual(second.get_json()["text"], body["text"])

        detail = self.client.get(f"/api/materials/{material_id}")
        self.assertEqual(detail.status_code, 200)
        self.assertTrue(detail.get_json()["hasMoreText"])

        missing = self.client.get("/api/materials/mat-missing/preview")
        self.assertEqual(missing.status_code, 404)

    # ------------------------------------------------------- rename/delete

    def test_rename_and_unit_change(self):
        created = self.upload(b"Cache replacement policies", "cache.txt")
        self.assertEqual(created.status_code, 201)
        material_id = created.get_json()["id"]

        renamed = self.client.patch(
            f"/api/materials/{material_id}",
            json={"name": "Cache policies handout", "unitId": self.unit_a},
        )
        self.assertEqual(renamed.status_code, 200, renamed.get_json())
        body = renamed.get_json()
        self.assertEqual(body["name"], "Cache policies handout")
        self.assertEqual(body["unitId"], self.unit_a)

        cleared = self.client.patch(
            f"/api/materials/{material_id}", json={"unitId": None}
        )
        self.assertEqual(cleared.status_code, 200)
        self.assertIsNone(cleared.get_json()["unitId"])

        empty_name = self.client.patch(
            f"/api/materials/{material_id}", json={"name": "   "}
        )
        self.assertEqual(empty_name.status_code, 400)

        nothing = self.client.patch(f"/api/materials/{material_id}", json={})
        self.assertEqual(nothing.status_code, 400)

        foreign_unit = self.client.patch(
            f"/api/materials/{material_id}", json={"unitId": self.unit_b}
        )
        self.assertEqual(foreign_unit.status_code, 400)

    def test_delete_removes_database_row_and_file(self):
        created = self.upload(b"Paging and segmentation", "memory.txt")
        self.assertEqual(created.status_code, 201)
        body = created.get_json()
        row = material_model.get_material(body["id"])
        path = material_service.stored_path(row["subject_id"], row["stored_name"])
        self.assertTrue(path.exists())

        first = self.client.delete(f"/api/materials/{body['id']}")
        self.assertEqual(first.status_code, 200)
        self.assertFalse(path.exists())
        self.assertIsNone(material_model.get_material(body["id"]))
        self.assertEqual(
            self.client.delete(f"/api/materials/{body['id']}").status_code, 404
        )

    def test_file_download_serves_original(self):
        created = self.upload(pdf_bytes(), "download-check.pdf")
        material_id = created.get_json()["id"]
        response = self.client.get(f"/api/materials/{material_id}/file")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data[:5], b"%PDF-")
        response.close()

    # ----------------------------------------------------------- persistence

    def test_materials_survive_backend_restart(self):
        created = self.upload(b"Persisted material text", "persistence.txt")
        self.assertEqual(created.status_code, 201)
        material_id = created.get_json()["id"]

        restarted = create_app()
        restarted.testing = True
        client = restarted.test_client()
        from auth_helpers import login
        login(client, self.test_email, self.test_password)
        listing = client.get("/api/materials?query=Persisted")
        self.assertEqual(listing.status_code, 200)
        ids = [item["id"] for item in listing.get_json()["materials"]]
        self.assertIn(material_id, ids)
        detail = client.get(f"/api/materials/{material_id}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.get_json()["status"], "ready")

    def test_existing_features_are_untouched(self):
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        body = health.get_json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["materials"]["types"], ["pdf", "docx", "txt"])

        subjects = self.client.get("/api/subjects")
        self.assertEqual(subjects.status_code, 200)
        ids = [item["subject"]["id"] for item in subjects.get_json()["subjects"]]
        self.assertIn(self.subject_a["id"], ids)
        self.assertIn(self.subject_b["id"], ids)

        missing_ai = self.client.post(
            "/api/study/explain", json={"subjectId": "sub-nope", "topicId": "topic-nope"}
        )
        self.assertEqual(missing_ai.status_code, 404)

        chat = self.client.post(
            "/api/chat/sessions", json={"subjectId": self.subject_a["id"]}
        )
        self.assertEqual(chat.status_code, 400)


if __name__ == "__main__":
    unittest.main()
