import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

from pydantic import ValidationError

from fastapi.testclient import TestClient

from runai.api import Onboarding, RaceGoal, app
from runai.preparation import MINIMUM_WEEKS, assess_goal, local_today


class PreparationTests(unittest.TestCase):
    today = date(2026, 11, 29)

    def payload(self, distance, race_date, level="beginner", **goal_fields):
        return {
            "profile": {"level": level},
            "goal": {"distance": distance, "race_date": race_date, **goal_fields},
        }

    def test_exact_minimum_and_previous_day_for_every_distance(self):
        for distance, weeks in MINIMUM_WEEKS.items():
            with self.subTest(distance=distance):
                earliest = self.today + timedelta(weeks=weeks)
                accepted = assess_goal("beginner", distance, earliest, today=self.today)
                warned = assess_goal(
                    "beginner", distance, earliest - timedelta(days=1), today=self.today
                )
                self.assertIsNone(accepted.date_error)
                self.assertIsNone(accepted.preparation_warning)
                self.assertEqual(accepted.earliest_date, earliest)
                self.assertIsNone(warned.date_error)
                self.assertIn(earliest.strftime("%d/%m/%Y"), warned.preparation_warning)

    def test_past_dates_are_rejected_for_both_profiles(self):
        for level in ("beginner", "experienced"):
            assessment = assess_goal(
                level, "5k", self.today - timedelta(days=1), today=self.today
            )
            self.assertIn("déjà passée", assessment.date_error)
            self.assertIsNone(assessment.preparation_warning)

    def test_today_warns_without_blocking_a_beginner(self):
        assessment = assess_goal("beginner", "5k", self.today, today=self.today)
        self.assertEqual(assessment.available_days, 0)
        self.assertIsNone(assessment.date_error)
        self.assertIsNotNone(assessment.preparation_warning)

    def test_changing_distance_rechecks_the_same_date(self):
        race_date = self.today + timedelta(weeks=10)
        self.assertIsNone(assess_goal("beginner", "5k", race_date, today=self.today).preparation_warning)
        self.assertIsNotNone(assess_goal("beginner", "marathon", race_date, today=self.today).preparation_warning)

    def test_longer_preparation_does_not_certify_a_beginner_time(self):
        for weeks in (9, 21, 104):
            assessment = assess_goal(
                "beginner", "half", self.today + timedelta(weeks=weeks), 7170, today=self.today
            )
            self.assertEqual(assessment.target_status, "needs_reference")
            self.assertAlmostEqual(assessment.target_pace_seconds_per_km, 339.85, places=2)

    def test_experienced_profile_has_no_beginner_minimum(self):
        assessment = assess_goal("experienced", "marathon", self.today, today=self.today)
        self.assertIsNone(assessment.minimum_weeks)
        self.assertIsNone(assessment.date_error)
        self.assertIsNone(assessment.preparation_warning)

    @patch("runai.preparation.local_today", return_value=today)
    def test_api_model_accepts_insufficient_delay(self, _today):
        for distance, weeks in MINIMUM_WEEKS.items():
            earliest = self.today + timedelta(weeks=weeks)
            with self.subTest(distance=distance):
                Onboarding.model_validate(self.payload(distance, earliest - timedelta(days=1)))
                Onboarding.model_validate(self.payload(distance, earliest))

    @patch("runai.preparation.local_today", return_value=today)
    def test_api_model_rejects_past_dates_even_with_a_slow_target(self, _today):
        with self.assertRaises(ValidationError):
            Onboarding.model_validate(self.payload(
                "5k", self.today - timedelta(days=1), intent="target_time", target_seconds=7200
            ))

    @patch("runai.preparation.local_today", return_value=today)
    def test_legacy_minutes_are_accepted_with_short_preparation(self, _today):
        accepted = Onboarding.model_validate(self.payload(
            "half", self.today + timedelta(weeks=9), intent="target_time", target_minutes=119
        ))
        self.assertEqual(accepted.goal.target_seconds, 7140)

    @patch("runai.preparation.local_today", return_value=today)
    def test_api_saves_short_preparation_warning_and_still_rejects_past_dates(self, _today):
        client = TestClient(app)
        with patch("runai.api.psycopg.connect") as connect:
            response = client.post("/runners", json=self.payload(
                "half", (self.today + timedelta(weeks=9)).isoformat(),
                intent="target_time", target_seconds=7200,
            ))
            self.assertEqual(response.status_code, 201)
            assessment = response.json()["assessment"]
            self.assertIsNone(assessment["date_error"])
            self.assertIn("Tu peux continuer", assessment["preparation_warning"])
            self.assertEqual(assessment["target_status"], "needs_reference")
            stored = connect.return_value.__enter__.return_value.execute.call_args.args[1][2].obj
            self.assertEqual(stored["assessment"], assessment)
            connect.reset_mock()
            rejected = client.post("/runners", json=self.payload(
                "half", (self.today - timedelta(days=1)).isoformat(),
            ))
            self.assertEqual(rejected.status_code, 422)
            connect.assert_not_called()

    def test_historical_goals_remain_readable(self):
        historical = RaceGoal(
            distance="5k", race_date=self.today - timedelta(days=400), target_minutes=30
        )
        self.assertEqual(historical.target_seconds, 1800)

    def test_date_uses_casablanca_at_utc_day_boundary(self):
        instant = datetime(2026, 6, 29, 23, 30, tzinfo=timezone.utc)
        with patch("runai.preparation.datetime") as clock:
            clock.now.side_effect = lambda zone: instant.astimezone(zone)
            self.assertEqual(local_today(), date(2026, 6, 30))

    def test_boundary_changes_the_next_day(self):
        race_date = self.today + timedelta(weeks=9)
        self.assertIsNone(assess_goal("beginner", "5k", race_date, today=self.today).preparation_warning)
        self.assertIsNotNone(assess_goal(
            "beginner", "5k", race_date, today=self.today + timedelta(days=1)
        ).preparation_warning)


if __name__ == "__main__":
    unittest.main()
