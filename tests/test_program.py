import unittest
from datetime import date, timedelta

from runai.program import MIN_DISTANCE_KM, propose_program, weekly_distances
from runai.program_ai import DraftSettings, draft_settings, generate_training_plan


class ProgramTests(unittest.TestCase):
    today = date(2026, 11, 30)

    def test_model_generates_workout_loads_and_rejects_excess(self):
        race = self.today + timedelta(weeks=12)
        answers = {"level": "experienced", "distance": "half", "date": race,
                   "weekly_km": 34, "intent": "finish"}
        plan = propose_program("experienced", "half", race, today=self.today,
                               intent="finish", weekly_km=34, current_sessions=3, desired_sessions=3)
        rows = weekly_distances(plan.weeks, 34, 3)
        def model(context, schema):
            workouts = [[{"kind": slot["types"][0], "load": slot["max"]}
                         for slot in week["seances"]] for week in context["semaines"]]
            workouts[0][0]["load"] -= 1
            return {"weeks": workouts}
        weeks, distances = generate_training_plan(answers, plan.weeks, rows, generate=model)
        self.assertEqual(weeks[0].sessions[0].day, plan.weeks[0].sessions[0].day)
        self.assertEqual(distances[0][0], rows[0][0] - 1)

        def excess(context, schema):
            response = model(context, schema)
            response["weeks"][0][0]["load"] += 2
            return response
        with self.assertRaises(ValueError):
            generate_training_plan(answers, plan.weeks, rows, generate=excess)

        def incomplete(context, schema):
            return {"weeks": model(context, schema)["weeks"][:-1]}
        with self.assertRaises(ValueError):
            generate_training_plan(answers, plan.weeks, rows, generate=incomplete)

    def test_short_semi_replaces_day_before_intervals_in_both_modes(self):
        race = self.today + timedelta(days=17)
        draft = DraftSettings(easy_minutes=30, long_minutes=40, progression_minutes=2, quality_after_weeks=2)
        for settings in (None, draft):
            with self.subTest(ai=settings is not None):
                plan = propose_program("experienced", "half", race, today=self.today,
                                       weekly_km=34, current_sessions=3, desired_sessions=3,
                                       records={"half": 6540}, target_seconds=6300,
                                       draft=settings, recent_runs=3)
                distances = weekly_distances(plan.weeks, 34, 3)
                for week, row in zip(plan.weeks, distances, strict=True):
                    for session, distance in zip(week.sessions, row, strict=True):
                        if (race - session.day).days <= 3:
                            self.assertEqual(session.label, "Footing avant la course")
                            self.assertLessEqual(distance, 30)

    def test_long_session_respects_recent_distance_and_independent_progression(self):
        plan = propose_program("experienced", "half", self.today + timedelta(weeks=12),
                               today=self.today, weekly_km=34, current_sessions=2, desired_sessions=3)
        rows = weekly_distances(plan.weeks, 34, 2, recent_long_km=10)
        self.assertLessEqual(max(rows[0]), 100)
        self.assertEqual(sum(rows[1]), sum(rows[2]))
        peak = max(rows[0])
        for week, row in zip(plan.weeks[1:], rows[1:], strict=True):
            for session, amount in zip(week.sessions, row, strict=True):
                self.assertGreater(amount, 0)
                if session.label == "Sortie longue facile":
                    self.assertLessEqual(amount, peak + 5)
                    peak = max(peak, amount)

    def test_tiny_mileage_starts_in_minutes(self):
        plan = propose_program("experienced", "5k", self.today + timedelta(weeks=12),
                               today=self.today, weekly_km=MIN_DISTANCE_KM / 10, current_sessions=1)
        self.assertEqual(plan.weeks[0].sessions[0].label, "Marche et course")
        self.assertEqual(len(plan.weeks[0].sessions), 1)
        self.assertLess(plan.weeks[-1].planned_seconds, plan.weeks[-2].planned_seconds)

    def test_frequency_and_reprise_for_three_profile_examples(self):
        race = self.today + timedelta(weeks=24)
        first = propose_program("beginner", "5k", race, today=self.today,
                                weekly_km=0, current_sessions=0, desired_sessions=1)
        self.assertEqual([s.label for s in first.weeks[0].sessions], ["Marche et course"])
        semi = propose_program("experienced", "half", race, today=self.today, weekly_km=34,
                               current_sessions=2, desired_sessions=4, records={"half":6540},
                               intent="improve", target_seconds=6300)
        self.assertEqual([len(w.sessions) for w in semi.weeks[:4]], [2, 2, 3, 3])
        self.assertEqual(semi.weeks[2].planned_seconds, semi.weeks[1].planned_seconds)
        self.assertEqual(semi.weeks[2].phase, "Transition de fréquence")
        self.assertEqual(semi.reference, ("half", 6540))
        finish = propose_program("experienced", "10k", race, today=self.today, weekly_km=18,
                                 current_sessions=3, desired_sessions=3, intent="finish")
        self.assertEqual(len(finish.weeks[0].sessions), 3)
        self.assertIsNone(finish.reference)
        comeback = propose_program("experienced", "10k", race, today=self.today, weekly_km=0,
                                   current_sessions=0, desired_sessions=3, records={"10k":3000})
        self.assertEqual(comeback.weeks[0].phase, "Découverte")
        self.assertIsNone(comeback.reference)

    def test_pain_stops_calendar_and_short_deadline_keeps_first_session(self):
        race = self.today + timedelta(days=2)
        paused = propose_program("beginner", "5k", race, today=self.today, running_pain=True)
        self.assertFalse(paused.weeks)
        self.assertIn("pause", paused.warning)
        short = propose_program("beginner", "5k", race, today=self.today, weekly_km=0)
        self.assertIsNotNone(short.warning)
        self.assertEqual(len(short.weeks[0].sessions), 1)

    def test_ai_draft_rejects_excessive_starting_load(self):
        answers = {"level": "experienced", "distance": "half",
                   "date": self.today + timedelta(weeks=21), "intent": "finish"}
        model = lambda *_: dict(easy_minutes=25, long_minutes=60,
                                progression_minutes=2, quality_after_weeks=4)
        with self.assertRaises(ValueError):
            draft_settings(answers, 2, 35, weekly_km=12, today=self.today, generate=model)

    def test_ai_draft_uses_average_weekly_distance(self):
        answers = {"level": "experienced", "distance": "half",
                   "date": self.today + timedelta(weeks=21), "intent": "finish"}

        def model(context, schema):
            self.assertEqual(context["kilometres_par_semaine_en_moyenne"], 12.5)
            self.assertEqual(schema["properties"]["progression_minutes"]["maximum"], 2)
            return dict(easy_minutes=30, long_minutes=50,
                        progression_minutes=2, quality_after_weeks=4)

        draft_settings(answers, 3, 60, weekly_km=12.5, today=self.today, generate=model)

    def test_half_marathon_goal_progresses_during_the_long_base_block(self):
        plan = propose_program(
            "experienced", "half", date(2027, 4, 25), today=self.today,
            records={"half": 6540}, intent="target_time", target_seconds=6300,
        )
        self.assertEqual(len(plan.weeks), 21)
        self.assertEqual(plan.weeks[0].sessions[2].duration, "Jusqu’à 36 min")
        self.assertEqual(plan.weeks[2].sessions[2].duration, "Jusqu’à 46 min")
        self.assertEqual(plan.weeks[3].phase, "Semaine de récupération")
        self.assertIn("accélérations", plan.weeks[1].sessions[1].label)
        self.assertTrue(any("4:59/km" in s.instructions for w in plan.weeks for s in w.sessions))

    def test_short_beginner_calendar_keeps_the_original_prefix(self):
        race = self.today + timedelta(days=10)
        short = propose_program("beginner", "half", race, today=self.today)
        full = propose_program("beginner", "half", self.today + timedelta(weeks=21), today=self.today)
        self.assertIsNotNone(short.warning)
        self.assertEqual(short.weeks[0].sessions[:2], full.weeks[0].sessions[:2])
        self.assertEqual([s.day for s in short.weeks[1].sessions],
                         [s.day for s in full.weeks[1].sessions[:2]])
        self.assertTrue(all(s.planned_seconds <= 20 * 60 for s in short.weeks[1].sessions))
        self.assertTrue(all(session.day < race for week in short.weeks for session in week.sessions))
        self.assertEqual(full.weeks[8].phase, "Découverte")
        self.assertEqual(full.weeks[9].phase, "Préparation spécifique")

    def test_experienced_record_and_intent_affect_sessions(self):
        race = self.today + timedelta(weeks=8)
        faster = propose_program("experienced", "10k", race, today=self.today,
                                 records={"5k": 1800, "10k": 2600}, intent="improve")
        slower = propose_program("experienced", "10k", race, today=self.today,
                                 records={"10k": 3600}, intent="finish")
        self.assertEqual(faster.reference, ("10k", 2600))
        self.assertNotEqual(faster.weeks[0].sessions[0].duration, slower.weeks[0].sessions[0].duration)
        self.assertIn("soutenus", faster.weeks[2].sessions[1].label)
        self.assertEqual(slower.weeks[2].sessions[1].label, "Footing facile")

    def test_same_day_has_warning_and_no_training_session(self):
        result = propose_program("experienced", "marathon", self.today, today=self.today)
        self.assertTrue(result.warning)
        self.assertFalse(result.weeks)
