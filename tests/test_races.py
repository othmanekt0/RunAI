import unittest
from datetime import date, timedelta
from unittest.mock import patch

from fastapi import HTTPException

from runai.api import Onboarding, create_runner
from runai.preparation import local_today
from runai.races import (
    Race, _load_catalog, cities_for_country, parse_calendar, regional_catalog, search_races,
)


def calendar_fixture(name="Example Marathon", categories="M,H,R", status="", end="20270927"):
    html = f"""
    <div class="calendar-item">
      <div class="calendar-date calendar-date-ok">
        <a href="https://www.aims-worldrunning.org/events/123.ics">26</a>
      </div>
      <div class="calendar-race-name">
        <a href="https://www.aims-worldrunning.org/races/321.html">{name}</a>
        <p class="calendar-supinfo"><a class="calendar-country-code">GER</a> {categories}</p>
      </div>
    </div>""".encode()
    ics = rf"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:aims-worldrunning.org-123
SUMMARY:{name}
DTSTART;VALUE=DATE:20270926
DTEND;VALUE=DATE:{end}
LOCATION:Office address\, arbitrary city
URL:https://example.org/race
{status}
END:VEVENT
END:VCALENDAR""".encode()
    return ics, html


class RaceTests(unittest.TestCase):
    def test_country_uses_calendar_country_and_end_is_exclusive(self):
        race = parse_calendar(*calendar_fixture())[0]
        self.assertEqual(race.country, "Allemagne")
        self.assertEqual(race.end_date, race.start_date)
        self.assertEqual(race.distances, ("marathon", "half"))

    def test_only_explicit_short_distances_are_added(self):
        race = parse_calendar(*calendar_fixture("Example 15km, 10km & 5K", "R"))[0]
        self.assertEqual(set(race.distances), {"5k", "10k"})
        with self.assertRaises(ValueError):
            parse_calendar(*calendar_fixture("Example 15km", "R"))

    def test_cancelled_events_are_excluded(self):
        with self.assertRaises(ValueError):
            parse_calendar(*calendar_fixture(status="STATUS:CANCELLED"))

    def test_multiple_days_are_preserved(self):
        race = parse_calendar(*calendar_fixture(end="20270929"))[0]
        self.assertEqual(race.end_date, date(2027, 9, 28))

    def test_search_country_distance_accent_and_future(self):
        race = Race("one", "Semi de Fès", "Maroc", date(2027, 3, 1),
                    date(2027, 3, 1), ("half",), "https://example.org", None, ("Fès",))
        kwargs = {"today": date(2026, 11, 29), "distance": "half", "country": "Maroc"}
        self.assertEqual(search_races([race], city=" FES ", **kwargs), [race])
        self.assertEqual(search_races([race], city="Berlin", **kwargs), [])
        self.assertEqual(search_races([race], **(kwargs | {"distance": "5k"})), [])
        self.assertEqual(search_races([race], **(kwargs | {"country": "France"})), [])
        self.assertEqual(search_races([race], **(kwargs | {"today": date(2027, 3, 2)})), [])

    def test_city_matches_the_venue_not_the_race_name(self):
        race = Race("one", "Le défi de Paris", "France", date(2027, 3, 1),
                    date(2027, 3, 1), ("10k",), "https://example.org", None, ("Lyon",))
        kwargs = {"today": date(2026, 11, 29), "country": "France"}
        self.assertEqual(search_races([race], city="Paris", **kwargs), [])
        self.assertEqual(search_races([race], city="Lyon", **kwargs), [race])
        self.assertEqual(search_races([race], city="Ly", **kwargs), [])

    def test_regional_catalog_has_explicit_cities_and_only_two_countries(self):
        with patch("runai.races.download", side_effect=OSError("offline")):
            _load_catalog.cache_clear()
            catalog = regional_catalog(_load_catalog(-2))
        races = [Race.from_dict(value) for value in catalog["races"]]
        self.assertEqual({race.country for race in races}, {"Maroc", "France"})
        self.assertTrue(all(race.cities and race.verified_at for race in races))
        self.assertEqual(len({race.id for race in races}), len(races))
        self.assertTrue(all(set(race.cities) <= set(cities_for_country(race.country)) for race in races))
        self.assertNotIn("Paris", cities_for_country("Maroc"))
        self.assertNotIn("Rabat", cities_for_country("France"))
        self.assertEqual(cities_for_country("Allemagne"), [])
        self.assertTrue(search_races(races, today=date(2026, 11, 29), country="Maroc", city="Rabat", distance="10k"))
        self.assertTrue(search_races(races, today=date(2026, 11, 29), country="France", city="Annecy", distance="5k"))
        self.assertFalse(search_races(races, today=date(2030, 1, 1), country="France", city="Annecy"))
        # Nice-Cannes is discoverable from either endpoint, without duplicating the event.
        for city in ("Nice", "Cannes"):
            self.assertTrue(search_races(races, today=date(2026, 11, 29), country="France", city=city))
        _load_catalog.cache_clear()

    def test_snapshot_is_reported_when_network_fails(self):
        _load_catalog.cache_clear()
        with patch("runai.races.download", side_effect=OSError("offline")):
            catalog = _load_catalog(-1)
        self.assertEqual(catalog["mode"], "snapshot")
        self.assertTrue(catalog["races"])
        self.assertIn("loaded_at", catalog)
        _load_catalog.cache_clear()

    def test_api_rejects_forged_date_and_distance(self):
        race_day = local_today() + timedelta(weeks=40)
        race = Race("one", "Example Marathon", "Allemagne", race_day, race_day,
                    ("marathon",), "https://example.org", None)
        catalog = {"races": [race.to_dict()]}
        for distance, selected_date in (("half", race_day), ("marathon", race_day + timedelta(days=1))):
            onboarding = Onboarding.model_validate({
                "profile": {"level": "experienced"},
                "goal": {"distance": distance, "race_date": selected_date, "event_id": "one"},
            })
            with self.subTest(distance=distance, selected_date=selected_date):
                with patch("runai.api.load_catalog", return_value=catalog), patch("runai.api.psycopg.connect") as connect:
                    with self.assertRaises(HTTPException) as error:
                        create_runner(onboarding)
                    self.assertEqual(error.exception.status_code, 422)
                    connect.assert_not_called()
