import unittest
from datetime import timedelta
from unittest.mock import patch
from fastapi.testclient import TestClient
from runai.api import app
from runai.preparation import local_today

class TargetTests(unittest.TestCase):
    def test_all_distances_and_intents_enforce_strict_improvement(self):
        client=TestClient(app)
        for distance,record in (("5k",1500),("10k",3200),("half",7200),("marathon",15000)):
            for intent in ("target_time","improve"):
                for delta in (-1,0,1):
                    with self.subTest(distance=distance,intent=intent,delta=delta):
                        payload={"profile":{"level":"experienced","personal_records_seconds":{distance:record}},
                                 "goal":{"distance":distance,"race_date":(local_today()+timedelta(weeks=40)).isoformat(),
                                         "intent":intent,"target_seconds":record+delta}}
                        with patch("runai.api.psycopg.connect") as connect:
                            response=client.post("/runners",json=payload)
                            rejected = intent == "improve" and delta >= 0
                            self.assertEqual(response.status_code, 422 if rejected else 201)
                            if rejected: connect.assert_not_called()

    def test_no_cross_distance_comparison_and_legacy_minutes(self):
        client=TestClient(app)
        payload={"profile":{"level":"experienced","personal_records_seconds":{"5k":1500}},
                 "goal":{"distance":"10k","race_date":(local_today()+timedelta(weeks=40)).isoformat(),
                         "intent":"target_time","target_minutes":50}}
        with patch("runai.api.psycopg.connect"):
            self.assertEqual(client.post("/runners",json=payload).status_code,201)
        payload["goal"]["distance"]="5k"
        payload["goal"]["intent"]="improve"
        with patch("runai.api.psycopg.connect") as connect:
            self.assertEqual(client.post("/runners",json=payload).status_code,422)
            connect.assert_not_called()
