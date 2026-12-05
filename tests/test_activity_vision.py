from datetime import date
import unittest

from pydantic import ValidationError

from runai.activity_vision import VisionFields


class VisionFieldsTests(unittest.TestCase):
    def test_normalized_fields_and_long_time(self):
        fields = VisionFields.model_validate_json(
            '{"day":"2026-12-09","distance_km":11,"moving_time":"1:06:12","tagged_activity":false}'
        )
        scan = fields.as_scan()
        self.assertEqual((scan.day, scan.distance, scan.duration_seconds), (date(2026, 12, 9), 11.0, 3972))

    def test_missing_duration_and_tag(self):
        fields = VisionFields.model_validate_json(
            '{"day":null,"distance_km":5.5,"moving_time":null,"tagged_activity":true}'
        )
        self.assertIsNone(fields.as_scan().duration_seconds)
        self.assertTrue(fields.as_scan().tagged)

    def test_invalid_time_and_impossible_distance_are_rejected(self):
        with self.assertRaises(ValidationError):
            VisionFields.model_validate_json(
                '{"day":null,"distance_km":4.5,"moving_time":"27:85","tagged_activity":false}'
            )
        with self.assertRaises(ValidationError):
            VisionFields.model_validate_json(
                '{"day":null,"distance_km":400,"moving_time":"27:12","tagged_activity":false}'
            )
