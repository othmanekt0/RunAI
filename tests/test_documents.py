import tempfile
import unittest
from pathlib import Path

import pymupdf

from runai.documents import extract, passages


class DocumentTests(unittest.TestCase):
    def test_pages_provenance_ocr_and_stable_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with pymupdf.open() as pdf:
                pdf.new_page().insert_text((50, 50), "First page contains a unique reference and enough words for this extraction test.")
                pdf.new_page()
                pdf.new_page().insert_text((50, 50), "Third page contains a different reference and enough words for this extraction test.")
                pdf.save(root / "test.pdf")
            source = {"id": "test", "filename": "test.pdf", "rights_status": "documented", "source_url": "https://example.org"}
            first = extract(source, root)
            self.assertEqual(first, extract(source, root))
            self.assertEqual([p["page"] for p in first["pages"]], [1, 2, 3])
            self.assertEqual(first["pages"][1]["status"], "needs_ocr")
            self.assertEqual(first["pages"][1]["passages"], [])
            self.assertIn("Third", first["pages"][2]["passages"][0]["text"])
            self.assertEqual(first["pages"][2]["passages"][0]["page"], 3)
            self.assertFalse(first["index_ready"])
            with pymupdf.open(root / "test.pdf") as pdf:
                pdf[0].insert_text((50, 90), "Updated version")
                pdf.save(root / "updated.pdf")
            changed = extract(dict(source, filename="updated.pdf"), root)
            self.assertNotEqual(first["sha256"], changed["sha256"])
            self.assertNotEqual(first["pages"][0]["passages"][0]["id"], changed["pages"][0]["passages"][0]["id"])

    def test_rights_and_path_checks(self):
        with self.assertRaises(ValueError):
            extract({"rights_status": "pending"}, Path("."))
        with self.assertRaises(ValueError):
            extract({"rights_status": "documented", "filename": "../outside.pdf"}, Path("."))

    def test_chunk_coverage(self):
        words = [str(i) for i in range(400)]
        chunks = passages(" ".join(words))
        self.assertEqual(set(" ".join(chunks).split()), set(words))
        self.assertTrue(all(len(chunk.split()) <= 180 for chunk in chunks))
        self.assertEqual(chunks[0].split()[-30:], chunks[1].split()[:30])
        self.assertEqual(passages(""), [])
        with self.assertRaises(ValueError):
            passages("text", size=10, overlap=10)
