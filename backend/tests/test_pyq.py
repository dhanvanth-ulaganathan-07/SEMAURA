"""Phase 4.2 previous year question paper tests.

Everything runs against the real local pipeline: PyMuPDF builds and reads the
sample papers, the deterministic extractor finds questions, and TF-IDF matching
groups repeats. No AI provider is called.

Run from the backend directory:

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import io
import os
import tempfile
import unittest

_TEST_ROOT = tempfile.mkdtemp(prefix="semaura-pyq-tests-")

# Set every path the backend reads so the suite never touches project data.
os.environ["DATABASE_PATH"] = os.path.join(_TEST_ROOT, "pyq-test.db")
os.environ["UPLOAD_DIR"] = os.path.join(_TEST_ROOT, "uploads")
os.environ["MATERIAL_DIR"] = os.path.join(_TEST_ROOT, "materials")
os.environ["PYQ_DIR"] = os.path.join(_TEST_ROOT, "pyq")
os.environ["MAX_MATERIAL_MB"] = "1"
os.environ["MAX_PYQ_MB"] = "1"
os.environ.setdefault("LLM_API_KEY", "test-key")

from app import create_app  # noqa: E402
from auth_helpers import register_and_login  # noqa: E402
from config import MAX_PYQ_BYTES  # noqa: E402
from models import pyq as pyq_model  # noqa: E402
from models import subject as subject_model  # noqa: E402
from models import syllabus as syllabus_model  # noqa: E402
from services import pyq_service  # noqa: E402

SYLLABUS = [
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
            {"name": "Paging", "subtopics": ["Segmentation"]},
            {"name": "Virtual memory", "subtopics": []},
        ],
    },
]

PAPER_2023 = [
    [
        "SECTION A",
        "1. Explain the functions of an operating system. Discuss process",
        "management, memory management and file systems. (8 marks)",
        "2. Define deadlock and list the four necessary conditions. (5 marks)",
        "SECTION B",
        "3. Describe the role of the kernel in interrupt handling and system calls. (10 marks)",
        "4. Explain round robin scheduling with a time quantum. (16 marks)",
    ]
]

PAPER_2024 = [
    [
        "PART A",
        "1. Explain the functions of an operating system. Discuss process",
        "management, memory management and file system. (8 marks)",
        "2. Define paging and segmentation. (2 marks)",
        "3. Explain round robin scheduling with a time quantum and context",
        "switching. (16 marks)",
        "4. Discuss normalization with functional dependencies. (13 marks)",
    ]
]

PAPER_2025 = [
    [
        "1. Define paging and segmentation. (2 marks)",
        "2. Describe the role of the kernel in interrupt handling and system calls. (10 marks)",
    ]
]


def paper_bytes(pages: list[list[str]]) -> bytes:
    import fitz

    document = fitz.open()
    for lines in pages:
        page = document.new_page()
        y = 80
        for line in lines:
            page.insert_text((56, y), line, fontsize=10)
            y += 15
    data = document.tobytes()
    document.close()
    return data


class PyqTests(unittest.TestCase):
    counter = 0

    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.app.testing = True
        cls.client = cls.app.test_client()
        cls.test_email = "pyq@example.com"
        cls.test_password = "Passw0rd!"
        cls.user_id = register_and_login(cls.client, email=cls.test_email, password=cls.test_password)

    def tearDown(self):
        subject_id = getattr(self, "subject_id", None)
        if subject_id:
            self.client.delete(f"/api/subjects/{subject_id}")

    # ------------------------------------------------------------- helpers

    def new_subject(self) -> dict:
        type(self).counter += 1
        index = type(self).counter
        subject = subject_model.create_subject(
            name=f"Operating Systems {index}", code=f"CS {400 + index}", user_id=type(self).user_id
        )
        document = syllabus_model.create_document(
            subject_id=subject["id"],
            filename=f"syllabus-{index}.pdf",
            stored_name=f"seed-{index}.pdf",
            size=1024,
            sha256=f"seed-sha-{index}",
        )
        units = syllabus_model.replace_units(subject["id"], document["id"], SYLLABUS)
        self.subject_id = subject["id"]
        self.subject = subject
        self.units = units
        self.topics = {
            topic["name"]: {"id": topic["id"], "unitId": unit["id"], "unitNumber": unit["unitNumber"]}
            for unit in units
            for topic in unit["topics"]
        }
        return subject

    def upload(
        self,
        data: bytes,
        *,
        subject_id: str | None = None,
        filename: str = "question-paper.pdf",
        year: object = 2023,
        term: str = "",
        content_type: str | None = None,
    ):
        form: dict[str, object] = {
            "subject_id": subject_id or self.subject_id,
            "exam_year": str(year),
        }
        if term:
            form["exam_term"] = term
        if content_type:
            form["file"] = (io.BytesIO(data), filename, content_type)
        else:
            form["file"] = (io.BytesIO(data), filename)
        return self.client.post(
            "/api/pyq/papers", data=form, content_type="multipart/form-data"
        )

    def upload_paper(self, pages: list[list[str]], year: int = 2023, term: str = ""):
        response = self.upload(paper_bytes(pages), year=year, term=term)
        self.assertEqual(response.status_code, 201, response.get_json())
        body = response.get_json()
        self.assertEqual(body["status"], "ready", body)
        return body

    def questions(self, paper_id: str) -> list[dict]:
        response = self.client.get(f"/api/pyq/papers/{paper_id}/questions")
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()["questions"]

    def groups(self) -> list[dict]:
        response = self.client.get(f"/api/pyq/groups?subjectId={self.subject_id}")
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()["groups"]

    def analysis(self) -> dict:
        response = self.client.get(f"/api/pyq/analysis?subjectId={self.subject_id}")
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()

    # -------------------------------------------------------------- upload

    def test_valid_pdf_upload_extracts_questions(self):
        self.new_subject()
        paper = self.upload_paper(PAPER_2023, year=2023, term="End semester")
        self.assertEqual(paper["examYear"], 2023)
        self.assertEqual(paper["examTerm"], "End semester")
        self.assertEqual(paper["pageCount"], 1)
        self.assertEqual(paper["questionCount"], 4)
        self.assertIn("4 question(s)", paper["message"])

        questions = self.questions(paper["id"])
        self.assertEqual([item["number"] for item in questions], ["1", "2", "3", "4"])
        self.assertEqual([item["marks"] for item in questions], [8, 5, 10, 16])
        self.assertTrue(all(item["page"] == 1 for item in questions))
        self.assertEqual(questions[0]["section"], "Section A")
        self.assertEqual(questions[2]["section"], "Section B")
        self.assertIn("memory management", questions[0]["text"])
        self.assertNotIn("8 marks", questions[0]["text"])

    def test_page_numbers_are_preserved(self):
        self.new_subject()
        pages = [
            ["1. Define an operating system. (2 marks)"],
            ["2. Explain process scheduling. (8 marks)"],
        ]
        paper = self.upload_paper(pages)
        questions = self.questions(paper["id"])
        self.assertEqual([item["page"] for item in questions], [1, 2])
        self.assertEqual(paper["pageCount"], 2)

    def test_invalid_extension_is_rejected(self):
        self.new_subject()
        response = self.upload(
            b"%PDF-1.7\nfake", filename="paper.docx"
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(
            response.get_json()["error"]["code"], "unsupported_document_format"
        )

    def test_invalid_file_signature_is_rejected(self):
        self.new_subject()
        response = self.upload(b"this is not a pdf", filename="paper.pdf")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(
            response.get_json()["error"]["code"], "unsupported_document_format"
        )

    def test_wrong_mime_type_is_rejected(self):
        self.new_subject()
        response = self.upload(
            paper_bytes(PAPER_2023), content_type="image/png"
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(
            response.get_json()["error"]["code"], "unsupported_document_format"
        )

    def test_oversized_upload_is_rejected(self):
        self.new_subject()
        payload = b"%PDF-1.7\n" + b"a" * (MAX_PYQ_BYTES + 2048)
        response = self.upload(payload)
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.get_json()["error"]["code"], "file_too_large")

    def test_empty_pdf_is_rejected(self):
        self.new_subject()
        response = self.upload(b"")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"]["code"], "validation_error")

    def test_scanned_pdf_is_reported_without_fake_questions(self):
        import fitz

        self.new_subject()
        document = fitz.open()
        document.new_page()
        data = document.tobytes()
        document.close()

        response = self.upload(data, filename="scanned.pdf")
        self.assertEqual(response.status_code, 201, response.get_json())
        body = response.get_json()
        self.assertEqual(body["status"], "failed")
        self.assertEqual(body["error"]["code"], "scanned_pdf_requires_ocr")
        self.assertEqual(body["questionCount"], 0)
        row = pyq_model.get_paper(body["id"])
        self.assertTrue(
            pyq_service.stored_path(row["subject_id"], row["stored_name"]).exists()
        )

    def test_duplicate_upload_is_rejected(self):
        self.new_subject()
        data = paper_bytes(PAPER_2023)
        self.assertEqual(self.upload(data, year=2023).status_code, 201)
        again = self.upload(data, year=2024, filename="same-paper.pdf")
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.get_json()["error"]["code"], "duplicate_upload")

    def test_missing_examination_year_is_rejected(self):
        self.new_subject()
        form = {
            "subject_id": self.subject_id,
            "file": (io.BytesIO(paper_bytes(PAPER_2023)), "paper.pdf"),
        }
        missing = self.client.post(
            "/api/pyq/papers", data=form, content_type="multipart/form-data"
        )
        self.assertEqual(missing.status_code, 400)

        bad_year = self.upload(paper_bytes(PAPER_2023), year="twenty")
        self.assertEqual(bad_year.status_code, 400)

        out_of_range = self.upload(paper_bytes(PAPER_2023), year=1800)
        self.assertEqual(out_of_range.status_code, 400)

        missing_subject = self.upload(
            paper_bytes(PAPER_2023), subject_id="sub-does-not-exist"
        )
        self.assertEqual(missing_subject.status_code, 404)

    # ----------------------------------------------------------- extraction

    def test_question_extraction_flags_missing_marks(self):
        self.new_subject()
        paper = self.upload_paper(
            [["1. Differentiate between paging and segmentation.", "2. Explain virtual memory. (8 marks)"]]
        )
        questions = self.questions(paper["id"])
        self.assertEqual(len(questions), 2)
        self.assertIsNone(questions[0]["marks"])
        self.assertTrue(questions[0]["needsReview"])
        self.assertEqual(questions[0]["reviewReason"], "marks_missing")
        self.assertEqual(questions[1]["marks"], 8)
        self.assertFalse(questions[1]["needsReview"])

    def test_mark_extraction_handles_common_patterns(self):
        self.new_subject()
        paper = self.upload_paper(
            [
                [
                    "1. Define cache memory. 2 marks",
                    "2. Explain demand paging. [5 marks]",
                    "3. Compare paging and segmentation. - 13 marks",
                    "4. Design a file system. (16 Marks)",
                    "5. List the CPU scheduling criteria. (8 marks)",
                ]
            ]
        )
        questions = self.questions(paper["id"])
        self.assertEqual([item["marks"] for item in questions], [2, 5, 13, 16, 8])
        self.assertFalse(any(item["reviewReason"] == "marks_missing" for item in questions))

    def test_no_questions_found_is_not_a_successful_analysis(self):
        self.new_subject()
        response = self.upload(
            paper_bytes(
                [["Operating Systems - End Semester Examination", "Answer all questions in Part A."]]
            )
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        body = response.get_json()
        self.assertEqual(body["status"], "failed")
        self.assertEqual(body["error"]["code"], "no_questions_found")
        self.assertEqual(body["questionCount"], 0)

        analysis = self.analysis()
        self.assertTrue(analysis["isEmpty"])
        self.assertEqual(analysis["papersUsed"], 0)
        self.assertIn("no numbered questions", analysis["notice"])

    # ------------------------------------------------------------ duplicates

    def test_exact_duplicate_detection(self):
        self.new_subject()
        self.upload_paper(PAPER_2023, year=2023)
        self.upload_paper(PAPER_2025, year=2025)

        groups = self.groups()
        exact = [group for group in groups if group["kind"] == "exact"]
        self.assertTrue(exact, groups)
        kernel = next(
            group
            for group in exact
            if "kernel in interrupt handling" in group["label"]
        )
        self.assertEqual(kernel["appearances"], 2)
        self.assertEqual(kernel["years"], [2023, 2025])
        self.assertEqual(kernel["confidence"], 1.0)
        self.assertEqual(kernel["reviewState"], "unreviewed")
        self.assertEqual(len(kernel["items"]), 2)

    def test_near_duplicate_detection(self):
        self.new_subject()
        self.upload_paper(PAPER_2023, year=2023)
        self.upload_paper(PAPER_2024, year=2024)

        groups = self.groups()
        similar = [group for group in groups if group["kind"] == "similar"]
        self.assertTrue(similar, groups)
        functions = next(
            group
            for group in similar
            if "functions of an operating system" in group["label"]
        )
        self.assertEqual(functions["appearances"], 2)
        self.assertLess(functions["confidence"], 1.0)
        self.assertGreaterEqual(functions["confidence"], 0.72)
        self.assertIn("tf-idf", functions["method"])
        self.assertEqual(functions["years"], [2023, 2024])

    def test_unrelated_questions_are_not_grouped(self):
        self.new_subject()
        self.upload_paper(PAPER_2023, year=2023)
        groups = self.groups()
        labels = " ".join(group["label"] for group in groups)
        self.assertNotIn("normalization", labels)
        self.assertNotIn("deadlock", labels)

    def test_group_review_state_changes_analysis(self):
        self.new_subject()
        self.upload_paper(PAPER_2023, year=2023)
        self.upload_paper(PAPER_2025, year=2025)
        before = self.analysis()
        self.assertGreater(before["repeatedGroupCount"], 0)

        group = self.groups()[0]
        response = self.client.patch(
            f"/api/pyq/groups/{group['id']}", json={"reviewState": "dismissed"}
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["reviewState"], "dismissed")
        after = self.analysis()
        self.assertLess(after["repeatedGroupCount"], before["repeatedGroupCount"])

        bad = self.client.patch(
            f"/api/pyq/groups/{group['id']}", json={"reviewState": "maybe"}
        )
        self.assertEqual(bad.status_code, 400)
        missing = self.client.patch(
            "/api/pyq/groups/grp-missing", json={"reviewState": "confirmed"}
        )
        self.assertEqual(missing.status_code, 404)

    # --------------------------------------------------------- mapping

    def test_syllabus_mapping_and_unmapped(self):
        self.new_subject()
        paper = self.upload_paper(PAPER_2024, year=2024)
        questions = {item["number"]: item for item in self.questions(paper["id"])}

        scheduling = self.topics["Scheduling"]
        self.assertEqual(questions["3"]["topicId"], scheduling["id"])
        self.assertEqual(questions["3"]["topicName"], "Scheduling")
        self.assertEqual(questions["3"]["unitNumber"], 1)
        self.assertEqual(questions["3"]["unitTitle"], "Process management")
        self.assertGreater(questions["3"]["mappingConfidence"], 0)

        paging = self.topics["Paging"]
        self.assertEqual(questions["2"]["topicId"], paging["id"])

        unmapped = questions["4"]
        self.assertIsNone(unmapped["topicId"])
        self.assertIsNone(unmapped["unitId"])
        self.assertTrue(unmapped["needsReview"])
        self.assertEqual(unmapped["reviewReason"], "unmapped")

        analysis = self.analysis()
        self.assertEqual(analysis["unmappedCount"], 1)

    def test_manual_question_correction(self):
        self.new_subject()
        paper = self.upload_paper(PAPER_2024, year=2024)
        questions = {item["number"]: item for item in self.questions(paper["id"])}
        unmapped = questions["4"]
        target = self.topics["Virtual memory"]

        corrected = self.client.patch(
            f"/api/pyq/questions/{unmapped['id']}",
            json={
                "text": "Discuss normalization with functional dependencies and keys.",
                "marks": 13,
                "topicId": target["id"],
            },
        )
        self.assertEqual(corrected.status_code, 200, corrected.get_json())
        body = corrected.get_json()
        self.assertEqual(body["marks"], 13)
        self.assertEqual(body["topicId"], target["id"])
        self.assertEqual(body["unitId"], target["unitId"])
        self.assertEqual(body["unitNumber"], 2)
        self.assertFalse(body["needsReview"])
        self.assertGreater(body["mappingConfidence"], 0)

        cleared = self.client.patch(
            f"/api/pyq/questions/{unmapped['id']}",
            json={"unitId": None, "topicId": None},
        )
        self.assertEqual(cleared.status_code, 200)
        self.assertIsNone(cleared.get_json()["topicId"])
        self.assertIsNone(cleared.get_json()["unitId"])

        bad_marks = self.client.patch(
            f"/api/pyq/questions/{unmapped['id']}", json={"marks": "eight"}
        )
        self.assertEqual(bad_marks.status_code, 400)

        nothing = self.client.patch(
            f"/api/pyq/questions/{unmapped['id']}", json={}
        )
        self.assertEqual(nothing.status_code, 400)

        missing = self.client.patch(
            "/api/pyq/questions/q-missing", json={"marks": 4}
        )
        self.assertEqual(missing.status_code, 404)

    def test_single_shared_word_does_not_map_a_topic(self):
        type(self).counter += 1
        index = type(self).counter
        subject = subject_model.create_subject(name=f"Health Informatics {index}", user_id=self.user_id if hasattr(self, "user_id") else PyqTests.user_id)
        document = syllabus_model.create_document(
            subject_id=subject["id"],
            filename=f"health-{index}.pdf",
            stored_name=f"health-{index}.pdf",
            size=1024,
            sha256=f"health-sha-{index}",
        )
        syllabus_model.replace_units(
            subject["id"],
            document["id"],
            [
                {
                    "unit_number": 1,
                    "unit_title": "Health systems",
                    "topics": [{"name": "Health Care Systems", "subtopics": []}],
                }
            ],
        )
        self.subject_id = subject["id"]

        response = self.upload(
            paper_bytes(
                [
                    [
                        "1. Explain the functions of an operating system. Discuss",
                        "process management, memory management and file systems. (8 marks)",
                    ]
                ]
            )
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        question = self.questions(response.get_json()["id"])[0]
        self.assertIsNone(question["topicId"])
        self.assertIsNone(question["unitId"])
        self.assertEqual(question["reviewReason"], "unmapped")

    def test_mapping_rejects_another_subjects_topic(self):
        self.new_subject()
        own_subject = self.subject_id
        paper = self.upload_paper(PAPER_2024, year=2024)
        question_id = self.questions(paper["id"])[0]["id"]

        other = self.new_subject()
        other_topic = self.topics["Paging"]["id"]
        self.subject_id = own_subject

        response = self.client.patch(
            f"/api/pyq/questions/{question_id}", json={"topicId": other_topic}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"]["code"], "validation_error")

    # ---------------------------------------------------------- filters

    def test_year_and_subject_filtering(self):
        self.new_subject()
        first = self.upload_paper(PAPER_2023, year=2023)
        self.upload_paper(PAPER_2024, year=2024)

        by_year = self.client.get("/api/pyq/papers?year=2023")
        self.assertEqual(by_year.status_code, 200)
        ids = [item["id"] for item in by_year.get_json()["papers"]]
        self.assertEqual(ids, [first["id"]])

        by_subject = self.client.get(f"/api/pyq/papers?subjectId={self.subject_id}")
        self.assertEqual(len(by_subject.get_json()["papers"]), 2)

        questions_2024 = self.client.get(
            f"/api/pyq/questions?subjectId={self.subject_id}&year=2024"
        )
        self.assertEqual(questions_2024.status_code, 200)
        self.assertTrue(
            all(item["examYear"] == 2024 for item in questions_2024.get_json()["questions"])
        )

        by_marks = self.client.get(
            f"/api/pyq/questions?subjectId={self.subject_id}&marks=16"
        )
        self.assertEqual(by_marks.status_code, 200)
        self.assertEqual(len(by_marks.get_json()["questions"]), 2)

        bad_marks = self.client.get(
            f"/api/pyq/questions?subjectId={self.subject_id}&marks=eight"
        )
        self.assertEqual(bad_marks.status_code, 400)

        second = self.new_subject()
        second_paper = self.upload_paper(PAPER_2025, year=2025)
        other = self.client.get(f"/api/pyq/papers?subjectId={second['id']}")
        self.assertEqual(
            [item["id"] for item in other.get_json()["papers"]], [second_paper["id"]]
        )

    def test_question_search_and_review_filter(self):
        self.new_subject()
        self.upload_paper(PAPER_2024, year=2024)

        found = self.client.get(
            f"/api/pyq/questions?subjectId={self.subject_id}&query=normalization"
        )
        self.assertEqual(found.status_code, 200)
        self.assertEqual(len(found.get_json()["questions"]), 1)

        review = self.client.get(
            f"/api/pyq/questions?subjectId={self.subject_id}&review=needs"
        )
        self.assertEqual(review.status_code, 200)
        self.assertTrue(review.get_json()["questions"])

        unmapped = self.client.get(
            f"/api/pyq/questions?subjectId={self.subject_id}&review=unmapped"
        )
        self.assertEqual(len(unmapped.get_json()["questions"]), 1)

        bad_review = self.client.get(
            f"/api/pyq/questions?subjectId={self.subject_id}&review=everything"
        )
        self.assertEqual(bad_review.status_code, 400)

        no_subject = self.client.get("/api/pyq/questions")
        self.assertEqual(no_subject.status_code, 400)

    # --------------------------------------------------------- analysis

    def test_analysis_statistics(self):
        self.new_subject()
        self.upload_paper(PAPER_2023, year=2023)
        self.upload_paper(PAPER_2024, year=2024)

        body = self.analysis()
        self.assertFalse(body["isEmpty"])
        self.assertEqual(body["subjectName"], self.subject["name"])
        self.assertEqual(body["papersUsed"], 2)
        self.assertEqual(body["paperCount"], 2)
        self.assertEqual(body["questionCount"], 8)

        mark_total = sum(bucket["count"] for bucket in body["markBuckets"])
        self.assertEqual(mark_total, 8)
        self.assertEqual(
            {bucket["label"]: bucket["count"] for bucket in body["markBuckets"]},
            {"2 marks": 1, "5 marks": 1, "8 marks": 2, "10 marks": 1, "13 marks": 1, "16 marks": 2},
        )

        year_total = sum(bucket["count"] for bucket in body["yearBuckets"])
        self.assertEqual(year_total, 8)
        self.assertEqual([bucket["label"] for bucket in body["yearBuckets"]], ["2023", "2024"])

        unit_total = sum(bucket["count"] for bucket in body["unitBuckets"])
        self.assertEqual(unit_total, 8)
        self.assertIn("Unmapped", [bucket["label"] for bucket in body["unitBuckets"]])

        topic_total = sum(bucket["count"] for bucket in body["topicBuckets"])
        self.assertEqual(topic_total, 8)
        self.assertIn("Unmapped", [bucket["label"] for bucket in body["topicBuckets"]])

        self.assertGreaterEqual(body["repeatedGroupCount"], 1)
        self.assertEqual(
            body["repeatedGroupCount"],
            body["exactGroupCount"] + body["similarGroupCount"],
        )
        # 2024 Q4 (normalization) and 2023 Q3 (kernel) match no syllabus topic.
        self.assertEqual(body["unmappedCount"], 2)
        self.assertIn("never predict", body["notice"])
        self.assertTrue(body["repeats"])

    def test_analysis_of_empty_subject_is_explained(self):
        self.new_subject()
        body = self.analysis()
        self.assertTrue(body["isEmpty"])
        self.assertEqual(body["papersUsed"], 0)
        self.assertEqual(body["questionCount"], 0)
        self.assertEqual(body["markBuckets"], [])
        self.assertIn("No question papers", body["notice"])

    # ----------------------------------------------------------- deletion

    def test_paper_deletion_removes_file_and_questions(self):
        self.new_subject()
        paper = self.upload_paper(PAPER_2023, year=2023)
        row = pyq_model.get_paper(paper["id"])
        path = pyq_service.stored_path(row["subject_id"], row["stored_name"])
        self.assertTrue(path.exists())

        deleted = self.client.delete(f"/api/pyq/papers/{paper['id']}")
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(path.exists())
        self.assertIsNone(pyq_model.get_paper(paper["id"]))
        self.assertEqual(
            self.client.get(f"/api/pyq/papers/{paper['id']}").status_code, 404
        )
        self.assertEqual(
            self.client.get(f"/api/pyq/papers/{paper['id']}/questions").status_code, 404
        )
        remaining = self.client.get(
            f"/api/pyq/questions?subjectId={self.subject_id}"
        ).get_json()["questions"]
        self.assertEqual(remaining, [])
        self.assertEqual(self.groups(), [])

    def test_subject_deletion_removes_papers(self):
        self.new_subject()
        paper = self.upload_paper(PAPER_2023, year=2023)
        row = pyq_model.get_paper(paper["id"])
        path = pyq_service.stored_path(row["subject_id"], row["stored_name"])
        self.assertTrue(path.exists())

        response = self.client.delete(f"/api/subjects/{self.subject_id}")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(path.exists())
        self.assertIsNone(pyq_model.get_paper(paper["id"]))
        self.subject_id = None

    def test_paper_file_download(self):
        self.new_subject()
        paper = self.upload_paper(PAPER_2023, year=2023)
        response = self.client.get(f"/api/pyq/papers/{paper['id']}/file")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data[:5], b"%PDF-")
        response.close()

    # -------------------------------------------------------- persistence

    def test_papers_survive_backend_restart(self):
        self.new_subject()
        paper = self.upload_paper(PAPER_2023, year=2023)

        restarted = create_app()
        restarted.testing = True
        client = restarted.test_client()
        from auth_helpers import login
        login(client, PyqTests.test_email, PyqTests.test_password)
        listing = client.get(f"/api/pyq/papers?subjectId={self.subject_id}")
        self.assertEqual(listing.status_code, 200)
        ids = [item["id"] for item in listing.get_json()["papers"]]
        self.assertIn(paper["id"], ids)

        detail = client.get(f"/api/pyq/papers/{paper['id']}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(len(detail.get_json()["questions"]), 4)

        analysis = client.get(f"/api/pyq/analysis?subjectId={self.subject_id}")
        self.assertEqual(analysis.status_code, 200)
        self.assertEqual(analysis.get_json()["questionCount"], 4)

    # ------------------------------------------------------------- errors

    def test_invalid_ids_and_error_handling(self):
        self.new_subject()
        self.assertEqual(self.client.get("/api/pyq/papers/pyq-missing").status_code, 404)
        self.assertEqual(
            self.client.delete("/api/pyq/papers/pyq-missing").status_code, 404
        )
        self.assertEqual(
            self.client.get("/api/pyq/papers/pyq-missing/file").status_code, 404
        )
        self.assertEqual(
            self.client.get("/api/pyq/papers/pyq-missing/questions").status_code, 404
        )
        self.assertEqual(
            self.client.get("/api/pyq/papers?subjectId=sub-missing").status_code, 404
        )
        self.assertEqual(self.client.get("/api/pyq/analysis").status_code, 400)
        self.assertEqual(
            self.client.get("/api/pyq/analysis?subjectId=sub-missing").status_code, 404
        )
        self.assertEqual(self.client.get("/api/pyq/groups").status_code, 400)

    def test_existing_modules_still_work(self):
        self.new_subject()
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        body = health.get_json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["pyq"]["types"], ["pdf"])
        self.assertEqual(body["materials"]["types"], ["pdf", "docx", "txt"])

        subjects = self.client.get("/api/subjects")
        self.assertEqual(subjects.status_code, 200)
        ids = [item["subject"]["id"] for item in subjects.get_json()["subjects"]]
        self.assertIn(self.subject_id, ids)

        materials = self.client.get("/api/materials")
        self.assertEqual(materials.status_code, 200)
        self.assertEqual(materials.get_json()["materials"], [])

        missing_ai = self.client.post(
            "/api/study/explain",
            json={"subjectId": "sub-nope", "topicId": "topic-nope"},
        )
        self.assertEqual(missing_ai.status_code, 404)
        chat = self.client.post(
            "/api/chat/sessions", json={"subjectId": self.subject_id}
        )
        self.assertEqual(chat.status_code, 400)


if __name__ == "__main__":
    unittest.main()
