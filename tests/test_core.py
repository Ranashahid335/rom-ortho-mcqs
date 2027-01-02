"""Core unit tests for ROM – RANA'S Ortho MCQs (no SQLite required)."""

from __future__ import annotations

import ast
import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import pymupdf as fitz
from PIL import Image

from app.routers.pdf_upload import _match_parsed_question
from app.services.mcq_parser import guess_category_slug, parse_mcqs_from_text, question_numbers_from_text
from app.services.image_storage import upload_image_to_supabase
from app.services.pdf_extractor import EmbeddedImage, extract_embedded_images
from app.utils.text_normalize import normalize_mcq_stem

ROOT = Path(__file__).resolve().parent.parent


class CoreIntegrityTests(unittest.TestCase):
    def test_mcq_stem_normalization_ignores_numbering_case_and_punctuation(self) -> None:
        self.assertEqual(
            normalize_mcq_stem("Q1. What is the best treatment?"),
            normalize_mcq_stem("MCQ 5: WHAT IS THE BEST TREATMENT!"),
        )
        self.assertEqual(
            normalize_mcq_stem("12) Which sign indicates weakness?"),
            "which sign indicates weakness",
        )

    def test_no_sqlite_in_requirements(self) -> None:
        reqs = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
        self.assertNotIn("sqlite", reqs)
        self.assertIn("psycopg2-binary", reqs)
        self.assertIn("pypdf", reqs)
        self.assertIn("pytesseract", reqs)
        self.assertIn("pdf2image", reqs)
        self.assertIn("httpx", reqs)
        self.assertIn("pymupdf", reqs)

    def test_dockerfile_has_ocr_and_poppler(self) -> None:
        df = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("tesseract-ocr", df)
        self.assertIn("poppler-utils", df)

    def test_pwa_manifest_and_icons(self) -> None:
        manifest = json.loads((ROOT / "static" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["start_url"], "/")
        self.assertGreaterEqual(len(manifest["icons"]), 3)
        for icon in manifest["icons"]:
            path = ROOT / icon["src"].lstrip("/")
            self.assertTrue(path.exists(), f"Missing icon asset: {path}")

        sw = (ROOT / "static" / "sw.js").read_text(encoding="utf-8")
        self.assertIn("/api/", sw)
        self.assertIn("caches.open", sw)

    def test_fifteen_categories_and_starter_mcqs(self) -> None:
        src = (ROOT / "app" / "seed.py").read_text(encoding="utf-8")
        normalized = (
            src.replace("DifficultyLevel.EASY", '"easy"')
            .replace("DifficultyLevel.MEDIUM", '"medium"')
            .replace("DifficultyLevel.HARD", '"hard"')
        )
        tree = ast.parse(normalized)
        data = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                if node.targets[0].id in ("ORTHO_CATEGORIES", "STARTER_MCQS"):
                    data[node.targets[0].id] = ast.literal_eval(node.value)

        cats = data["ORTHO_CATEGORIES"]
        mcqs = data["STARTER_MCQS"]
        self.assertEqual(len(cats), 15)
        slugs = {c["slug"] for c in cats}
        self.assertEqual(len(slugs), 15)
        self.assertGreaterEqual(len(mcqs), 30)
        for idx, q in enumerate(mcqs, start=1):
            self.assertIn(q["slug"], slugs, f"MCQ #{idx} references unknown category slug")
            self.assertIn(q["correct_option"], q["options"], f"MCQ #{idx} answer key missing from options")

    def test_mcq_parser_inline_and_answer_key(self) -> None:
        slug_map = {
            "lower-limb-knee": 5,
            "paediatric-orthopaedics": 8,
            "hand-wrist": 3,
        }
        raw = """
1. Which sign indicates adductor pollicis weakness in ulnar nerve palsy?
A. Phalen sign
B. Froment sign
C. Tinel sign
D. Finkelstein test
Answer: B
Explanation: Froment sign detects compensatory FPL flexion during key pinch.

2. A 5-year-old boy presents with a Salter-Harris type V physeal injury. What is the main complication?
(A) Overgrowth
(B) Physeal growth arrest
(C) Recurrent dislocation
(D) Ganglion cyst

Answer Key:
2. B
"""
        parsed = parse_mcqs_from_text(raw, slug_map)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(question_numbers_from_text(raw), [1, 2])
        self.assertEqual(parsed[0]["correct_option"], "B")
        self.assertTrue(parsed[0]["answer_detected"])
        self.assertEqual(parsed[0]["suggested_category_slug"], "hand-wrist")
        self.assertEqual(parsed[1]["correct_option"], "B")
        self.assertEqual(parsed[1]["suggested_category_slug"], "paediatric-orthopaedics")

    def test_category_classifier(self) -> None:
        self.assertEqual(
            guess_category_slug("Osteosarcoma distal femur Codman triangle sunburst"),
            "orthopaedic-oncology-tumors",
        )
        self.assertEqual(
            guess_category_slug("Lewinnek safe zone acetabular cup total hip arthroplasty"),
            "arthroplasty-joint-reconstruction",
        )
        self.assertIsNone(guess_category_slug("An unrelated question with no category keywords"))

    def test_pdf_parser_does_not_assign_first_available_category_as_fallback(self) -> None:
        parsed = parse_mcqs_from_text(
            """1. Which unusual finding does this unrelated clinical test show?
A. Finding one
B. Finding two
Answer: A
""",
            {"orthopaedic-trauma-fractures": 1},
        )
        self.assertEqual(len(parsed), 1)
        self.assertIsNone(parsed[0]["suggested_category_slug"])
        self.assertIsNone(parsed[0]["suggested_category_id"])

    def test_pdf_image_matching_requires_page_and_question_identity(self) -> None:
        target = {"question_text": "The exact question"}
        parsed_by_page_number = {(2, 4): target}
        exact_image = EmbeddedImage(2, 4, False, b"image", "image/png", "exact.png")
        different_question = EmbeddedImage(2, 5, False, b"image", "image/png", "other.png")
        unanchored = EmbeddedImage(2, None, False, b"image", "image/png", "unanchored.png")
        wrong_page = EmbeddedImage(3, 4, False, b"image", "image/png", "wrong-page.png")

        self.assertIs(_match_parsed_question(exact_image, parsed_by_page_number), target)
        self.assertIsNone(_match_parsed_question(different_question, parsed_by_page_number))
        self.assertIsNone(_match_parsed_question(unanchored, parsed_by_page_number))
        self.assertIsNone(_match_parsed_question(wrong_page, parsed_by_page_number))

    def test_pdf_images_skip_small_assets_and_match_question_section(self) -> None:
        image_buffer = io.BytesIO()
        Image.new("RGB", (120, 120), "white").save(image_buffer, format="PNG")
        icon_buffer = io.BytesIO()
        Image.new("RGB", (32, 32), "black").save(icon_buffer, format="PNG")

        document = fitz.open()
        page = document.new_page()
        page.insert_text((50, 40), "1. Which radiograph finding is shown?")
        page.insert_text((50, 150), "Explanation: this is the relevant finding.")
        page.insert_image(fitz.Rect(50, 180, 170, 300), stream=image_buffer.getvalue())
        page.insert_image(fitz.Rect(200, 180, 232, 212), stream=icon_buffer.getvalue())

        images = extract_embedded_images(document.tobytes(), max_pages=1)
        document.close()

        self.assertEqual(len(images), 1)
        self.assertEqual(images[0].page_number, 1)
        self.assertEqual(images[0].question_number, 1)
        self.assertTrue(images[0].explanation_image)
        self.assertEqual(images[0].content_type, "image/png")

    def test_supabase_image_upload_uses_storage_auth_and_public_url(self) -> None:
        response = httpx.Response(200, request=httpx.Request("POST", "https://storage.example"))
        with patch.dict(
            "os.environ",
            {"SUPABASE_URL": "https://storage.example/", "SUPABASE_SERVICE_KEY": "test-key"},
        ), patch("app.services.image_storage.httpx.post", return_value=response) as post:
            url = upload_image_to_supabase(b"image-bytes", "clinical photo.png", "image/png")

        request = post.call_args
        self.assertIn("/storage/v1/object/mcq-images/", request.args[0])
        self.assertEqual(request.kwargs["headers"]["Authorization"], "Bearer test-key")
        self.assertEqual(request.kwargs["headers"]["apikey"], "test-key")
        self.assertEqual(request.kwargs["headers"]["Content-Type"], "image/png")
        self.assertTrue(url.startswith("https://storage.example/storage/v1/object/public/mcq-images/"))


if __name__ == "__main__":
    unittest.main()
