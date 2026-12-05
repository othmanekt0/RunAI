import tempfile
import unittest
from pathlib import Path

from runai.annotation_review import load_annotations, save_annotation


class AnnotationReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "human.csv"
        self.candidate = {
            "query_id": 4, "query_split": "test", "question": "Question",
            "passage_id": "source-a", "document_family": "source-a", "page": 3,
            "source": "https://example.test/source.pdf", "source_split": "test",
            "same_split": "yes", "pilot_label": 1,
        }

    def tearDown(self):
        self.temp.cleanup()

    def test_saves_blind_judgment_and_updates_existing_pair(self):
        self.assertEqual(save_annotation(self.path, self.candidate, 2, "Réponse directe."), 1)
        self.assertEqual(save_annotation(self.path, self.candidate, 1, "Réponse partielle."), 1)
        rows = load_annotations(self.path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[("4", "source-a")]["human_label"], "1")
        self.assertEqual(rows[("4", "source-a")]["comment"], "Réponse partielle.")
        self.assertNotIn("pilot_label", self.path.read_text(encoding="utf-8-sig"))

    def test_rejects_invalid_label_and_comment(self):
        with self.assertRaises(ValueError):
            save_annotation(self.path, self.candidate, 3)
        with self.assertRaises(ValueError):
            save_annotation(self.path, self.candidate, 1, "x" * 501)


if __name__ == "__main__":
    unittest.main()
