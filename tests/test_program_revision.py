from datetime import date, timedelta
import unittest

from runai.program import ProgramWeek, Session
from runai.program_revision import apply_proposal, closed_week_index, validated_revision_reason, week_results
from runai.revision_sources import cited_passages, find_revision_passages


class RevisionTests(unittest.TestCase):
    start = date(2026, 12, 5)

    def test_completed_short_and_unknown_are_distinct(self):
        days = [self.start + timedelta(days=i) for i in (0, 2, 4)]
        week = ProgramWeek(self.start, "Base", tuple(Session(day, "Footing facile", "40 min", "") for day in days))
        entries = {days[0]: {"distance": 9.0}, days[1]: {"distance": 8.9}}
        self.assertEqual(list(week_results(week, [100] * 3, entries, {}).values()),
                         ["réalisée", "écourtée", None])
        self.assertEqual(week_results(week, [100] * 3, entries, {days[2]: "manquée"})[days[2]], "manquée")
        self.assertEqual(week_results(week, None, {days[0]: {"duration": 36}}, {})[days[0]], "réalisée")

    def test_revision_only_changes_future_sessions_in_next_week(self):
        second = self.start + timedelta(days=7)
        past = Session(self.start, "Footing facile", "30 min", "Facile")
        same_day = Session(second, "Footing facile", "30 min", "Facile")
        quality = Session(second + timedelta(days=2), "Intervalles", "30 min", "Blocs", quality_min_tenths=30)
        long = Session(second + timedelta(days=4), "Sortie longue facile", "50 min", "Facile")
        weeks = (ProgramWeek(self.start, "Base", (past,)), ProgramWeek(second, "Base", (same_day, quality, long)))
        self.assertIsNone(closed_week_index(weeks, second - timedelta(days=1)))
        self.assertEqual(closed_week_index(weeks, second), 0)
        updated, rows = apply_proposal(weeks, [[60], [60, 60, 100]], 0, second, "recovery")
        self.assertEqual(updated[0], weeks[0])
        self.assertEqual(updated[1].sessions[0], same_day)
        self.assertEqual(updated[1].sessions[1].quality_min_tenths, 0)
        self.assertEqual(rows, [[60], [60, 48, 80]])

    def test_recovery_limits_growth_until_original_plan_is_reached(self):
        weeks = tuple(ProgramWeek(self.start + timedelta(weeks=index), "Préparation", (
            Session(self.start + timedelta(weeks=index, days=2), "Sortie longue facile", "60 min", "Facile"),
        )) for index in range(6))
        original = [[280], [300], [320], [330], [240], [200]]
        updated, rows = apply_proposal(weeks, original, 0, self.start + timedelta(days=7), "recovery")
        self.assertEqual(rows, [[280], [240], [264], [290], [240], [200]])
        self.assertEqual(updated[0], weeks[0])
        self.assertEqual(updated[4:], weeks[4:])
        self.assertEqual(updated[2].sessions[0].label, "Sortie longue facile allégée")
        self.assertEqual([week.sessions[0].day for week in updated], [week.sessions[0].day for week in weeks])

    def test_minutes_based_plan_rebuilds_without_changing_race_window(self):
        weeks = tuple(ProgramWeek(self.start + timedelta(weeks=index), "Base", (
            Session(self.start + timedelta(weeks=index, days=2), "Marche et course", "30 min", "Facile",
                    race_window=index == 2),
        )) for index in range(4))
        updated, rows = apply_proposal(weeks, None, 0, self.start + timedelta(days=7), "recovery")
        self.assertIsNone(rows)
        self.assertEqual([w.planned_seconds for w in updated], [1800, 1440, 1584, 1742])
        self.assertTrue(updated[2].sessions[0].race_window)

class RevisionSourceTests(unittest.TestCase):
    def test_sources_match_profile_and_confirmed_outcome(self):
        self.assertFalse(find_revision_passages("beginner", "5k", ["réalisée"]))
        self.assertFalse(find_revision_passages("experienced", "10k", ["manquée"]))
        beginner = find_revision_passages("beginner", "5k", ["écourtée"])
        self.assertEqual([p.id for p in beginner], ["nhs-c25k-repeat"])
        half = find_revision_passages("experienced", "half", ["manquée", "réalisée"])
        self.assertEqual([p.id for p in half], ["higdon-half-flexibility"])
        self.assertEqual(cited_passages(half, ["nhs-c25k-repeat", "unknown"]), ())
        self.assertEqual(cited_passages(half, [half[0].id, half[0].id]), half)

    def test_explanation_cannot_attribute_product_percentages_to_document(self):
        reason = validated_revision_reason("Selon la source la charge doit baisser de 20 %.", ["écourtée"])
        self.assertNotIn("%", reason)
        self.assertIn("sortie écourtée", reason)
