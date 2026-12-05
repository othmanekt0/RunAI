import unittest
from datetime import date, timedelta

from runai.program import ProgramWeek, Session, fit_quality_to_distance, propose_program, weekly_distances
from runai.week_review import apply_reviews, review_week


class WeekReviewTests(unittest.TestCase):
    def test_light_week_caps_following_weeks_until_another_review(self):
        today = date(2026, 12, 4)
        plan = propose_program("experienced", "10k", today + timedelta(weeks=8),
                               today=today, weekly_km=20, current_sessions=3, desired_sessions=3)
        rows = weekly_distances(plan.weeks, 20, 3)
        keys = [f"weekly_review_{w.start.isoformat()}" for w in plan.weeks]
        feedback = {keys[0]: (3, "Trop difficile", False)}
        _, adjusted, _ = apply_reviews(plan.weeks, rows, feedback)
        self.assertEqual(sum(adjusted[1]), 136)
        self.assertLessEqual(sum(adjusted[2]), 136)
        _, resumed, _ = apply_reviews(plan.weeks, rows, feedback | {keys[1]: (3, "Gérable", False)})
        self.assertGreater(sum(resumed[2]), 136)
        self.assertLessEqual(sum(resumed[2]), 146)
        self.assertLessEqual(sum(resumed[3]), sum(resumed[2]))

    def test_reported_shorter_sessions_use_actual_volume(self):
        today = date(2026, 12, 4)
        plan = propose_program("experienced", "10k", today + timedelta(weeks=8),
                               today=today, weekly_km=20, current_sessions=3, desired_sessions=3)
        rows = weekly_distances(plan.weeks, 20, 3)
        key = f"weekly_review_{today.isoformat()}"
        _, adjusted, decisions = apply_reviews(plan.weeks, rows, {key: (3, "Gérable", False, 100)})
        self.assertEqual(decisions[key].title, "Répéter")
        self.assertEqual(sum(adjusted[1]), 100)
        self.assertLessEqual(sum(adjusted[2]), 100)

    def test_incomplete_discovery_week_keeps_the_walk_run_sequence(self):
        today = date(2026, 12, 4)
        plan = propose_program("beginner", "5k", today + timedelta(weeks=12),
                               today=today, weekly_km=0, current_sessions=0, desired_sessions=3)
        key = f"weekly_review_{today.isoformat()}"
        weeks, _, _ = apply_reviews(plan.weeks, None, {key: (1, "Gérable", False)})
        expected = [s.instructions for s in plan.weeks[0].sessions]
        self.assertEqual([s.instructions for s in weeks[1].sessions], expected)
        self.assertEqual([s.instructions for s in weeks[2].sessions], expected)
        self.assertLess(weeks[-1].planned_seconds, weeks[0].planned_seconds)

    def test_discovery_resumes_at_next_unfinished_block_after_repetition(self):
        today = date(2026, 12, 4)
        plan = propose_program("beginner", "5k", today + timedelta(weeks=12),
                               today=today, weekly_km=0, current_sessions=0, desired_sessions=3)
        keys = [f"weekly_review_{w.start.isoformat()}" for w in plan.weeks]
        feedback = {keys[0]: (1, "Gérable", False), keys[1]: (2, "Gérable", False)}
        weeks, _, _ = apply_reviews(plan.weeks, None, feedback)
        expected = [s.instructions for s in plan.weeks[1].sessions]
        self.assertEqual([s.instructions for s in weeks[2].sessions], expected)
        self.assertEqual([s.instructions for s in weeks[3].sessions], expected)
        self.assertTrue(all(s.race_window for s in weeks[-1].sessions))
    def test_feedback_changes_next_calendar_and_pain_clears_future_sessions(self):
        today = date(2026, 12, 4)
        weeks = [ProgramWeek(today + timedelta(weeks=i), "Base", tuple(
            Session(today + timedelta(weeks=i, days=2 * j), "Footing", "25 min", "")
            for j in range(count)
        )) for i, count in enumerate((2, 2, 3, 3))]
        rows = [(50, 70), (50, 70), (30, 20, 70), (30, 20, 70)]
        keys = [f"weekly_review_{w.start.isoformat()}" for w in weeks]
        gated, _, _ = apply_reviews(weeks, rows, {})
        self.assertEqual(len(gated[2].sessions), 2)
        ok = (2, "Gérable", False)
        approved, _, _ = apply_reviews(weeks, rows, {keys[0]: ok, keys[1]: ok})
        self.assertEqual(len(approved[2].sessions), 3)
        reduced, adjusted, _ = apply_reviews(weeks, rows, {keys[1]: (2, "Trop difficile", False)})
        self.assertEqual(len(reduced[2].sessions), 2)
        self.assertLessEqual(sum(adjusted[2]), 96)
        paused, adjusted, _ = apply_reviews(weeks, rows, {keys[1]: (2, "Gérable", True)})
        self.assertTrue(all(not w.sessions for w in paused[2:]))
        self.assertEqual(adjusted[2:], [(), ()])

    def test_quality_session_is_replaced_when_distance_is_insufficient(self):
        today = date(2026, 12, 4)
        week = ProgramWeek(today, "Spécifique", (
            Session(today, "Intervalles à l’allure cible", "30 min", "Blocs", quality_min_tenths=60),
        ))
        self.assertEqual(fit_quality_to_distance([week], [(35,)])[0].sessions[0].label, "Footing facile")
        self.assertEqual(fit_quality_to_distance([week], [(60,)])[0], week)
    def review(self, **overrides):
        case = dict(planned=2, completed=2, effort="Gérable", pain=False,
                    volume=240, next_planned=3, next_volume=250, previous_week_tolerated=True)
        return review_week(**(case | overrides))

    def test_progression_requires_complete_manageable_week(self):
        self.assertEqual(self.review().next_sessions, 3)
        self.assertEqual(self.review(previous_week_tolerated=False).next_sessions, 2)
        for decision in (self.review(completed=1), self.review(effort="Non évalué")):
            self.assertEqual((decision.title, decision.next_sessions, decision.next_volume), ("Répéter", 2, 240))

    def test_difficulty_and_pain_take_priority(self):
        light = self.review(effort="Trop difficile")
        self.assertEqual((light.title, light.next_sessions, light.next_volume), ("Alléger", 2, 192))
        self.assertEqual(self.review(pain=True, effort="Trop difficile").next_sessions, 0)

    def test_review_cannot_increase_a_lower_planned_week(self):
        light = self.review(effort="Trop difficile", next_planned=1, next_volume=125)
        self.assertEqual((light.next_sessions, light.next_volume), (1, 125))
        self.assertEqual(self.review(next_planned=0, next_volume=0).title, "Fin du calendrier")
