from datetime import date
import unittest

from runai.activity_ocr import ActivityScan, parse_capture_text


class ActivityOcrTests(unittest.TestCase):
    def test_ocr_punctuation_in_moving_time(self):
        for value in ("27:12", "27•.12", "27 . 12"):
            with self.subTest(value=value):
                self.assertEqual(
                    parse_capture_text(f"30 November 2026 at 20:18\nDistance\n5.01 km\n"
                                       f"Moving Time\n{value}\nAvg Pace\n5:26 /km"),
                    ActivityScan(date(2026, 11, 30), 5.01, 1632, False),
                )

    def test_moving_time_does_not_use_pace_and_rejects_invalid_seconds(self):
        self.assertIsNone(parse_capture_text("Moving Time\nAvg Pace\n5:26 /km").duration_seconds)
        self.assertIsNone(parse_capture_text("Moving Time\n27•.72").duration_seconds)

    def test_duration_with_hour_minute_and_second_units(self):
        self.assertEqual(parse_capture_text("Moving Time\n1 h 06 min 12 s").duration_seconds, 3972)
        self.assertIsNone(parse_capture_text("Moving Time\nAvg Pace\n5:26 /km").duration_seconds)
