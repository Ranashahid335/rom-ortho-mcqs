"""Core unit tests for ROM – RANA'S Ortho MCQs (no SQLite required)."""

from __future__ import annotations

import ast
import json
import unittest
from pathlib import Path

from app.services.mcq_parser import guess_category_slug, parse_mcqs_from_text

ROOT = Path(__file__).resolve().parent.parent


class CoreIntegrityTests(unittest.TestCase):
    def test_no_sqlite_in_requirements(self) -> None:
        reqs = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
        self.assertNotIn("sqlite", reqs)
        self.assertIn("psycopg2-binary", reqs)
        self.assertIn("pypdf", reqs)
        self.assertIn("pytesseract", reqs)
        self.assertIn("pdf2image", reqs)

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


if __name__ == "__main__":
    unittest.main()
