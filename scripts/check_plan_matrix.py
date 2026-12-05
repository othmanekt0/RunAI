"""Check the calendar invariants on a deterministic profile/distance matrix."""
from datetime import timedelta
from itertools import product
from time import perf_counter
import json

from runai.preparation import local_today
from runai.program import fit_quality_to_distance, propose_program, weekly_distances


def run():
    start = local_today()
    cases = 0
    started = perf_counter()
    profiles = [
        {"level": "beginner", "weekly_km": 0, "current_sessions": 0},
        {"level": "beginner", "weekly_km": 12, "current_sessions": 2, "recent_easy_minutes": 20},
        {"level": "experienced", "weekly_km": 20, "current_sessions": 2},
        {"level": "experienced", "weekly_km": 45, "current_sessions": 3},
    ]
    for profile, distance, frequency, days in product(
        profiles, ("5k", "10k", "half", "marathon"), (1, 2, 3), (0, 3, 21, 126),
    ):
        cases += 1
        race = start + timedelta(days=days)
        plan = propose_program(distance=distance, race_date=race, today=start, intent="finish",
                               desired_sessions=frequency, **profile)
        sessions = [session for week in plan.weeks for session in week.sessions]
        dates = [session.day for session in sessions]
        assert dates == sorted(set(dates))
        assert all(start <= day < race for day in dates)
        assert all(len(week.sessions) <= frequency for week in plan.weeks)
        assert all(session.planned_seconds > 0 for session in sessions)
        assert all(not session.quality_min_tenths for session in sessions if (race - session.day).days <= 3)
        if sessions and profile["level"] == "experienced":
            rows = weekly_distances(plan.weeks, profile["weekly_km"], profile["current_sessions"])
            assert all(len(week.sessions) == len(row) for week, row in zip(plan.weeks, rows, strict=True))
            assert all(load > 0 for row in rows for load in row)
            adjusted = fit_quality_to_distance(plan.weeks, rows)
            assert all(session.quality_min_tenths <= load
                       for week, row in zip(adjusted, rows, strict=True)
                       for session, load in zip(week.sessions, row, strict=True))
    return {"planning_scenarios": cases, "passed": cases, "seconds": round(perf_counter() - started, 3)}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
