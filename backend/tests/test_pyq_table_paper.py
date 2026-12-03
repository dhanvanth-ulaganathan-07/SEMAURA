"""Realistic table-oriented question paper tests.

University papers print the question number, the wording, the marks and the
CO/Bloom's columns as table cells. The sample below is built the same way:
a ruled table with separate number, wording, marks and CO columns, Part A
questions pointing at their own table, one line of wording spilling into the
next question's cell, "Or" alternatives and nested identifiers.

Run from the backend directory:

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import os
import tempfile
import unittest

import fitz

# Never touch project data when this module runs on its own.
_TEST_ROOT = tempfile.mkdtemp(prefix="semaura-pyq-table-tests-")
os.environ.setdefault("DATABASE_PATH", os.path.join(_TEST_ROOT, "pyq-test.db"))
os.environ.setdefault("UPLOAD_DIR", os.path.join(_TEST_ROOT, "uploads"))
os.environ.setdefault("MATERIAL_DIR", os.path.join(_TEST_ROOT, "materials"))
os.environ.setdefault("PYQ_DIR", os.path.join(_TEST_ROOT, "pyq"))
os.environ.setdefault("MAX_PYQ_MB", "1")
os.environ.setdefault("LLM_API_KEY", "test-key")

from app import create_app
from auth_helpers import register_and_login
from models import pyq as pyq_model
from models import subject as subject_model
from services import pyq_service

# number, wording, marks, CO and Bloom's columns of the ruled table.
COLUMNS = [40.0, 118.0, 470.0, 556.0, 640.0, 760.0]


def table_paper_bytes() -> bytes:
    """Build the four-page table paper the extractor must read."""
    pages = [
        [
            {
                "number": "Q.No.",
                "lines": ["PART -A (10 * 2 = 20 Marks)"],
                "co": "CO No.",
                "bloom": "Revised Bloom's Cognitive Level",
            },
            {"number": "1", "lines": ["Select the stages of a learning", "pipeline and their order."], "co": "CO1"},
            {"number": "2", "lines": ["Identify two uses of data", "visualization."], "co": "CO1"},
            {"number": "3", "lines": ["Apply the bias-variance tradeoff", "to a linear model with"], "co": "CO2"},
            {"number": "4", "lines": ["overfitting.", "Explain how a poor model is", "improved by hyper"], "co": "CO2"},
            {"number": "", "lines": ["parameter tuning to optimize it."], "co": "CO2"},
            {"number": "5", "lines": ["Construct a KNN classifier for", "handwritten digits."], "co": "CO3"},
            {"number": "", "lines": ["Describe one advantage of", "spectral clustering."], "co": "CO3"},
            {"number": "7", "lines": ["Choose the parameters of a", "maximum likelihood estimate."], "co": "CO4"},
        ],
        [
            {"number": "", "lines": ["Demonstrate expectation", "maximization for two clusters."], "co": "CO4"},
            {"number": "", "lines": ["Identify a societal effect of", "reinforcement learning in cars"], "co": "CO5"},
            {"number": "10", "lines": ["on autonomous vehicles.", "Choose a model to classify", "road signs."], "co": "CO5"},
            {
                "number": "Q.No.",
                "lines": ["PART - B (4 * 16 = 64 Marks)"],
                "marks": "Marks",
                "co": "CO No.",
            },
            {"number": "11 (a)", "lines": ["Design a classification", "pipeline for imbalanced data."], "marks": "16", "co": "CO1"},
            {"number": "11 (b)", "lines": ["Or", "Experiment with cross-validation", "for model assessment."], "marks": "16", "co": "CO1"},
            {"number": "12 (a)", "lines": ["Design a KNN classifier for", "handwritten digits."], "marks": "16", "co": "CO2"},
            {"number": "12 (b)", "number_lines": ["(i)"], "lines": ["Construct a decision tree", "for a labelled example."], "marks": "8", "co": "CO2"},
        ],
        [
            {"number": "12 (b)(ii)", "lines": ["Experiment with a support", "vector machine for classification."], "marks": "8", "co": "CO2"},
            {"number": "13 (a)", "lines": ["Apply hierarchical clustering", "to group similar documents."], "marks": "16", "co": "CO3"},
            {"or": True},
            {"number": "13 (b)(i)", "lines": ["Use principal component", "analysis to reduce a dataset."], "marks": "8", "co": "CO3"},
            {"number": "13 (b)(ii)", "lines": ["Choose a hidden Markov model", "for weather states."], "marks": "8", "co": "CO3"},
            {"number": "14 (a)", "lines": ["Implement a rule learner on", "medical diagnoses."], "marks": "16", "co": "CO4"},
            {"or": True},
            {"number": "14 (b)", "lines": ["Design an ensemble model for", "road sign detection."], "marks": "16", "co": "CO4"},
            {
                "number": "Q.No.",
                "lines": ["PART - C (Scenario Based Question) (1 * 16 = 16 Marks)"],
                "marks": "Marks",
                "co": "CO No.",
            },
            {"number": "15 (a)", "lines": ["Apply AI to predict machine", "failures from sensor data."], "marks": "16", "co": "CO5"},
        ],
        [
            {"or": True},
            {"number": "15 (b)", "lines": ["Explain how cross-validation", "improves model reliability."], "marks": "16", "co": "CO5"},
            {
                "number": "Level",
                "lines": ["Cognitive Level Remembering Understanding Applying Analyzing Evaluating Creating"],
                "co": "",
            },
            {
                "number": "Percentage",
                "lines": ["0.00 2.22 97.78 0.00 0.00 0.00"],
                "co": "",
            },
        ],
    ]

    document = fitz.open()
    for rows in pages:
        page = document.new_page(width=842, height=1191)
        top = 70.0
        for row in rows:
            if row.get("or"):
                row_top, row_bottom = top, top + 26.0
                page.draw_line((COLUMNS[0], row_top), (COLUMNS[-1], row_top), width=0.7)
                page.draw_line((COLUMNS[0], row_bottom), (COLUMNS[-1], row_bottom), width=0.7)
                page.draw_line((COLUMNS[0], row_top), (COLUMNS[0], row_bottom), width=0.7)
                page.draw_line((COLUMNS[-1], row_top), (COLUMNS[-1], row_bottom), width=0.7)
                page.insert_text((COLUMNS[1] + 6, row_top + 18), "Or", fontsize=10, fontname="helv")
                top = row_bottom
                continue

            lines = row["lines"]
            number_lines = [row["number"], *row.get("number_lines", [])]
            row_height = 26.0 * max(len(lines), len(number_lines)) + 10.0
            row_top, row_bottom = top, top + row_height
            page.draw_line((COLUMNS[0], row_top), (COLUMNS[-1], row_top), width=0.7)
            page.draw_line((COLUMNS[0], row_bottom), (COLUMNS[-1], row_bottom), width=0.7)
            for column in COLUMNS:
                page.draw_line((column, row_top), (column, row_bottom), width=0.7)

            y = row_top + 17
            for number in number_lines:
                if number:
                    page.insert_text((COLUMNS[0] + 6, y), number, fontsize=10, fontname="helv")
                y += 13
            y = row_top + 17
            for line in lines:
                page.insert_text((COLUMNS[1] + 6, y), line, fontsize=10, fontname="helv")
                y += 13
            for key, column in (("marks", 470.0), ("co", 556.0), ("bloom", 640.0)):
                value = row.get(key)
                if value:
                    page.insert_text((column + 6, row_top + 17), value, fontsize=10, fontname="helv")
            top = row_bottom

    data = document.tobytes()
    document.close()
    return data


def plain_text_paper_bytes() -> bytes:
    """A readable PDF with no question numbering at all."""
    document = fitz.open()
    page = document.new_page()
    page.insert_text((56, 80), "A readable page about model evaluation and tuning.", fontsize=10)
    page.insert_text((56, 98), "Everything here is prose and nothing is numbered.", fontsize=10)
    data = document.tobytes()
    document.close()
    return data


class PyqTablePaperTests(unittest.TestCase):
    counter = 0

    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.app.testing = True
        cls.client = cls.app.test_client()
        cls.test_email = "tablepaper@example.com"
        cls.test_password = "Passw0rd!"
        cls.user_id = register_and_login(cls.client, email=cls.test_email, password=cls.test_password)

    def tearDown(self):
        subject_id = getattr(self, "subject_id", None)
        if subject_id:
            self.client.delete(f"/api/subjects/{subject_id}")

    def new_subject(self) -> dict:
        type(self).counter += 1
        index = type(self).counter
        subject = subject_model.create_subject(
            name=f"Machine Learning {index}", code=f"ML {500 + index}", user_id=type(self).user_id
        )
        self.subject_id = subject["id"]
        return subject

    def upload(self, data: bytes, filename: str):
        return self.client.post(
            "/api/pyq/papers",
            data={
                "subject_id": self.subject_id,
                "exam_year": "2025",
                "exam_term": "November/December",
                "file": (__import__("io").BytesIO(data), filename),
            },
            content_type="multipart/form-data",
        )

    def test_table_paper_is_extracted_with_alternatives_and_nesting(self):
        subject = self.new_subject()
        response = self.upload(table_paper_bytes(), "table-paper.pdf")
        self.assertEqual(response.status_code, 201, response.get_json())
        body = response.get_json()
        self.assertEqual(body["status"], "ready", body["message"])
        self.assertEqual(body["questionCount"], 22)

        response = self.client.get(
            "/api/pyq/questions", query_string={"paper_id": body["id"], "limit": 50}
        )
        self.assertEqual(response.status_code, 200)
        questions = response.get_json()["questions"]
        self.assertEqual(len(questions), 22)

        self.assertEqual(
            [question["number"] for question in questions],
            [str(number) for number in range(1, 11)]
            + [
                "11(a)",
                "11(b)",
                "12(a)",
                "12(b)(i)",
                "12(b)(ii)",
                "13(a)",
                "13(b)(i)",
                "13(b)(ii)",
                "14(a)",
                "14(b)",
                "15(a)",
                "15(b)",
            ],
        )
        self.assertEqual(
            [question["marks"] for question in questions],
            [2] * 10 + [16, 16, 16, 8, 8, 16, 8, 8, 16, 16, 16, 16],
        )
        self.assertEqual(
            [question["page"] for question in questions],
            [1] * 7 + [2] * 7 + [3] * 7 + [4],
        )
        self.assertEqual(
            [question["section"] for question in questions],
            ["Part A"] * 10 + ["Part B"] * 10 + ["Part C"] * 2,
        )
        for question in questions:
            self.assertNotIn(
                question["reviewReason"],
                {"marks_missing", "number_missing", "text_incomplete"},
                "table columns must not leave questions for review",
            )

        texts = [question["text"] for question in questions]
        for text in texts:
            self.assertNotIn("CO1", text)
            self.assertNotIn("CO2", text)
            self.assertNotIn("Q.No.", text)
            self.assertNotIn("Question", text)
            self.assertNotIn("Marks", text)
            self.assertFalse(text.startswith("Or"), text)
            self.assertNotEqual(text, "Or")
            self.assertTrue(len(text) >= pyq_service.PYQ_MIN_QUESTION_CHARS, text)

        # The last line of a question spills into the next question's cell.
        self.assertTrue(texts[2].endswith("overfitting."), texts[2])
        self.assertFalse(texts[3].startswith("overfitting"), texts[3])
        self.assertEqual(
            texts[2], "Apply the bias-variance tradeoff to a linear model with overfitting."
        )
        self.assertEqual(
            texts[3],
            "Explain how a poor model is improved by hyper parameter tuning to optimize it.",
        )
        self.assertEqual(texts[4], "Construct a KNN classifier for handwritten digits.")
        for text in texts:
            self.assertNotEqual(text, "parameter tuning to optimize it.")
            self.assertFalse(text.startswith("parameter tuning"), text)
        self.assertEqual(
            texts[8],
            "Identify a societal effect of reinforcement learning in cars on autonomous vehicles.",
        )
        self.assertEqual(texts[9], "Choose a model to classify road signs.")

        # "Or" alternatives stay separate records with distinct wording.
        self.assertNotEqual(texts[10], texts[11])
        self.assertIn("classification", texts[10])
        self.assertNotIn("classification", texts[11])
        self.assertNotEqual(texts[13], texts[14])
        self.assertNotEqual(texts[17], texts[18])

    def test_unreadable_numbering_keeps_paper_with_page_diagnostics(self):
        self.new_subject()
        response = self.upload(plain_text_paper_bytes(), "plain.pdf")
        self.assertEqual(response.status_code, 201, response.get_json())
        body = response.get_json()
        self.assertEqual(body["status"], "failed")
        self.assertEqual(body["error"]["code"], "no_questions_found")
        self.assertEqual(body["questionCount"], 0)
        self.assertIn("page 1", body["error"]["message"])
        self.assertNotIn("scanned", body["error"]["message"].lower())
        self.assertIsNotNone(pyq_model.get_paper(body["id"]))


if __name__ == "__main__":
    unittest.main()
