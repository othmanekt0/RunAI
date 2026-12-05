"""Run the V3 acceptance scenarios against the local PostgreSQL database."""
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from runai.api import app, connect_database
from runai.preparation import local_today
from runai.program import ProgramWeek, Session
from runai.program_revision import RevisionChoice, encode_plan, plan_fingerprint


def run():
    start = local_today()
    checkpoint = start + timedelta(days=7)
    race = start + timedelta(weeks=6)
    client = TestClient(app)
    weeks = tuple(ProgramWeek(start + timedelta(weeks=i), "Base", (
        Session(start + timedelta(weeks=i, days=2), "Footing facile", "40 min", "Facile"),
    )) for i in range(6))
    rows = [[80], [100], [120], [120], [100], [60]]
    for distance in ("half", "10k"):
        created = client.post("/runners", json={
            "profile": {"level": "experienced", "weekly_km": 24, "current_sessions": 3, "desired_sessions": 3},
            "goal": {"distance": distance, "race_date": str(race), "intent": "finish"},
        })
        assert created.status_code == 201, created.text
        runner = created.json()
        headers = {"Authorization": f"Bearer {runner['resume_code']}"}
        initial = encode_plan(start, weeks, rows, "reference")
        day = weeks[0].sessions[0].day.isoformat()
        request = {"base": plan_fingerprint(initial), "week": str(start), "cutoff": str(checkpoint), "reports": {}}

        def propose(criteria):
            return client.post("/workspace/revision-proposals", headers=headers, json=criteria)

        def decide(draft_id, accept):
            return client.post(f"/workspace/revision-proposals/{draft_id}/decision",
                               headers=headers, json={"accept": accept})

        def active():
            return client.get("/workspace", headers=headers).json()["plan"]

        def model(context, passages):
            return RevisionChoice(change="recovery", reason="La reprise sera progressive.",
                                  source_ids=[passage.id for passage in passages])

        try:
            assert client.put("/workspace/plan", headers=headers, json=initial).status_code == 200
            with patch("runai.workspace_store.local_today", return_value=checkpoint), patch("runai.api.ask_revision", side_effect=model) as generate:
                assert propose(request).status_code == 422
                assert propose(request | {"reports": {day: "réalisée"}}).status_code == 422
                generate.assert_not_called()
                log = {"distance": 6.4, "duration": 39, "effort": "Difficile"}
                assert client.put(f"/workspace/activities/{day}", headers=headers, json=log).status_code == 200

                first = propose(request)
                assert first.status_code == 201, first.text
                draft = first.json()
                assert bool(draft["sources"]) == (distance == "half")
                assert active() == initial
                assert decide(uuid4(), True).status_code == 409
                assert decide(draft["id"], False).json()["decision"] == "declined"
                assert decide(draft["id"], True).status_code == 409
                assert active() == initial

                stale = propose(request).json()
                assert client.put(f"/workspace/activities/{day}", headers=headers,
                                  json=log | {"distance": 6.2}).status_code == 200
                assert decide(stale["id"], True).status_code == 409
                assert active() == initial

                current = propose(request).json()
                applied = decide(current["id"], True)
                assert applied.status_code == 200, applied.text
                assert applied.json()["plan"] == current["plan"] == active()
                assert active()["weeks"][0] == initial["weeks"][0]
                assert decide(current["id"], True).status_code == 409

            with connect_database() as db:
                goal = db.execute("SELECT goal FROM runners WHERE id = %s", (runner["id"],)).fetchone()[0]
                assert [decision["decision"] for decision in goal["revision_decisions"]] == ["declined", "accepted"]
                assert goal["plan_revisions"][0]["sources"] == current["sources"]
            print(f"{distance}: incomplete/respected blocked, shortened reviewed, decline/stale/replay checked, accepted plan saved")
        finally:
            with connect_database() as db:
                db.execute("DELETE FROM runners WHERE id = %s", (runner["id"],))


if __name__ == "__main__":
    run()
