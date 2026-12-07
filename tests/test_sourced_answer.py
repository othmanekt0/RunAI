import unittest
from unittest.mock import Mock

from runai.sourced_answer import NO_ANSWER, answer_question


class SourcedAnswerTests(unittest.TestCase):
    def test_uncovered_equipment_question_abstains_even_with_a_workout_match(self):
        model = Mock()
        self.assertEqual(
            answer_question(
                "Quel poids de chaussures pour la semaine 2, séance 1 ?",
                [{"text": "Semaine 2, séance 1. Run : 90 seconds."}],
                model,
            ),
            (NO_ANSWER, []),
        )
        model.assert_not_called()

    def test_taper_question_keeps_both_reviewed_measurements(self):
        model = Mock()
        passage = {
            "id": "plos-resultats",
            "page": 8,
            "text": "Résumé de RunAI : une stratégie de 21 jours avec un volume réduit de 41 à 60 %.",
        }
        answer, refs = answer_question("Quelle baisse du volume et pendant combien de jours ?", [passage], model)
        self.assertIn("21 jours", answer)
        self.assertIn("41 à 60 %", answer)
        self.assertEqual(refs, [passage])
        model.assert_not_called()

    def test_repeated_session_uses_the_target_in_the_passage(self):
        model = Mock()
        passage = {"text": "Semaine 9, séance 3. Répéter la séance 1 de la semaine 9."}
        self.assertEqual(
            answer_question("Vers quelle séance renvoie le tableau ?", [passage], model),
            ("Répéter la séance 1 de la semaine 9.", [passage]),
        )
        model.assert_not_called()

    def test_invented_number_is_rejected_even_with_a_valid_citation(self):
        model = Mock(return_value={"answer": "Le volume baisse de 120 %.", "sources": [1]})
        self.assertEqual(
            answer_question("Quel volume ?", [{"text": "Réduction de 41 à 60 %."}], model),
            (NO_ANSWER, []),
        )

    def test_empty_search_skips_model(self):
        model = Mock()
        self.assertEqual(answer_question("Question hors corpus", [], model), (NO_ANSWER, []))
        model.assert_not_called()

    def test_citation_uses_retrieved_document_metadata(self):
        passage = {"text": "Run: 1 min 30 secs", "page": 1, "url": "https://example.org/source"}
        model = Mock(return_value={"answer": "Cours 1 min 30 s.", "sources": [1, 1]})
        self.assertEqual(answer_question("Durée ?", [passage], model), ("Cours 1 min 30 s.", [passage]))
        model.assert_called_once_with("Durée ?", [{"number": 1, "text": passage["text"]}])

    def test_unsupported_source_reference_is_rejected(self):
        for output in (
            {"answer": "Réponse inventée", "sources": [2]},
            {"answer": "Réponse sans référence", "sources": []},
            {"answer": "Faux lien https://example.org", "sources": [1]},
        ):
            self.assertEqual(
                answer_question("Question", [{"text": "Passage"}], Mock(return_value=output)),
                (NO_ANSWER, []),
            )
