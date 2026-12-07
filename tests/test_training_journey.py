"""End-to-end checks for the Streamlit demo and its training journal."""
from datetime import date, timedelta
from pathlib import Path
import unittest
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest

from runai.program import format_seconds, propose_program, weekly_distances


class TrainingJourneyTests(unittest.TestCase):
    def test_demo_rejection_keeps_the_existing_calendar(self):
        script = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        with patch("runai.workspace_client.load_local_workspace", return_value=None):
            app = AppTest.from_file(str(script), default_timeout=25).run()
            next(b for b in app.button if b.label == "Tester le programme démo").click().run()
            app.button(key="training_nav_plan").click().run()
            app.button(key="demo_reject_plan").click().run()
        self.assertFalse(app.exception, app.exception)
        self.assertTrue(any("Proposition de test rejetée" in entry.value for entry in app.warning))
        self.assertTrue(any("programme affiché est conservé" in entry.value for entry in app.info))
        self.assertNotIn("llm_training_plan", app.session_state)

    def test_twelve_week_demo_reconciles_every_logged_session(self):
        start = date(2026, 12, 5)
        race = start + timedelta(weeks=12)
        reference = propose_program(
            "experienced", "half", race, today=start, records={"half": 6540},
            intent="improve", target_seconds=6300, desired_sessions=3,
            current_sessions=3, weekly_km=34,
        )
        expected = weekly_distances(reference.weeks, 34, 3, recent_long_km=12)
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "streamlit_app.py"), default_timeout=20)
        with patch("runai.preparation.local_today", return_value=start) as clock, patch(
            "runai.workspace_client.load_local_workspace", return_value=None
        ):
            app.run()
            next(b for b in app.button if b.label == "Tester le programme démo").click().run()
            self.assertFalse(app.exception, app.exception)
            self.assertNotIn("runner_id", app.session_state)
            app.button(key="training_nav_activity").click().run()
            self.assertFalse(app.exception, app.exception)
            total_minutes = 0
            total_sessions = 0
            expected_minutes = []
            for week, amounts in zip(reference.weeks, expected, strict=True):
                weekly_minutes = 0
                for session, amount in zip(week.sessions, amounts, strict=True):
                    clock.return_value = session.day
                    app.run()
                    app.date_input[0].set_value(session.day).run()
                    duration = round(amount * 0.6)
                    app.number_input[0].set_value(amount / 10)
                    app.number_input[1].set_value(duration)
                    app.selectbox[0].select("Modérée")
                    next(b for b in app.button if b.label == "Enregistrer l’activité").click().run()
                    self.assertFalse(app.exception, app.exception)
                    self.assertTrue(app.success, session.day)
                    total_sessions += 1
                    weekly_minutes += duration
                expected_minutes.append(weekly_minutes)
                total_minutes += weekly_minutes

            clock.return_value = race
            with patch("streamlit.line_chart", wraps=st.line_chart) as chart:
                app.button(key="training_nav_progress").click().run()
                chart.assert_called_once()
            self.assertFalse(app.exception, app.exception)
            self.assertEqual(total_sessions, 36)
            self.assertEqual(len(expected_minutes), 12)
            total_distance = sum(sum(row) for row in expected) / 10
            self.assertEqual([metric.value for metric in app.metric], [
                "36 / 36", "36", f"{total_distance:.1f} km", format_seconds(total_minutes * 60),
            ])
            history = app.dataframe[0].value
            self.assertEqual(history["Sorties"].tolist(), [3] * 12)
            self.assertEqual(history["Minutes réalisées"].tolist(), expected_minutes)
            self.assertEqual(history["Km prévus"].tolist(), history["Km réalisés"].tolist())

            first = reference.weeks[0].sessions[0].day
            app.button(key=f"edit_activity_{first}").click().run()
            self.assertEqual(app.date_input[0].value, first)
            app.number_input[1].set_value(app.number_input[1].value + 3)
            next(b for b in app.button if b.label == "Enregistrer l’activité").click().run()
            app.button(key="training_nav_progress").click().run()
            self.assertEqual(app.metric[0].value, "36 / 36")
            self.assertEqual(app.metric[1].value, "36")
            self.assertEqual(app.metric[3].value, format_seconds((total_minutes + 3) * 60))

            app.button(key="training_nav_calendar").click().run()
            app.button(key=f"training_day_{race}").click().run()
            self.assertFalse(app.exception, app.exception)
            self.assertTrue(any("Jour de course" in element.value for element in app.markdown))
