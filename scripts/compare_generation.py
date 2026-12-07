"""Compare identical scenarios using rules, Ollama proposals and RunAI validation."""
from datetime import date, timedelta
import json
import os
from statistics import median
from time import perf_counter

from runai.program import MIN_DISTANCE_KM, fit_quality_to_distance, propose_program, weekly_distances
from runai.program_ai import over_budget_example, plan_with_fallback, request_plan
from runai.program_revision import apply_proposal, ask_revision, revision_context, week_load
from runai.revision_sources import find_revision_passages

START = date(2027, 1, 4)
SCENARIOS = (
    ("Débutant 5 km", "beginner", "5k", 0, 0, 3, 84, 0, None),
    ("Débutant 5 km à une sortie", "beginner", "5k", 0, 0, 1, 84, 0, None),
    ("Débutant avec aisance de 20 min", "beginner", "5k", 8, 2, 3, 63, 20, None),
    ("Débutant 10 km", "beginner", "10k", 0, 0, 3, 98, 0, None),
    ("Reprise sans volume", "experienced", "5k", 0, 0, 2, 56, 0, None),
    ("10 km en délai court", "experienced", "10k", 18, 2, 2, 21, 0, None),
    ("10 km avec chrono", "experienced", "10k", 25, 3, 3, 70, 0, 3000),
    ("Semi régulier", "experienced", "half", 34, 3, 3, 84, 0, 6540),
    ("Semi à deux sorties", "experienced", "half", 25, 3, 2, 70, 0, None),
    ("Marathon habitué", "experienced", "marathon", 52, 3, 3, 112, 0, 14400),
    ("Marathon en délai court", "experienced", "marathon", 42, 3, 3, 35, 0, None),
    ("5 km avec chrono", "experienced", "5k", 30, 3, 3, 49, 0, 1500),
)
REVIEWS = {2: ("écourtée",), 7: ("manquée",), 8: ("écourtée", "manquée"), 10: ("manquée", "manquée")}


def loads(weeks, rows):
    return [week_load(week, rows[index] if rows is not None else None) for index, week in enumerate(weeks)]


def changes(weeks, rows, final, final_rows):
    result = []
    for index, (before, after) in enumerate(zip(weeks, final, strict=True)):
        for slot, (a, b) in enumerate(zip(before.sessions, after.sessions, strict=True)):
            previous = a.planned_seconds if rows is None else rows[index][slot]
            updated = b.planned_seconds if final_rows is None else final_rows[index][slot]
            if (a.label, previous) != (b.label, updated):
                result.append({"day": a.day.isoformat(), "before": [a.label, previous], "after": [b.label, updated]})
    return result


def valid_calendar(weeks, rows, answers):
    sessions = [session for week in weeks for session in week.sessions]
    days = [session.day for session in sessions]
    return (days == sorted(set(days))
            and all(START <= day < answers["date"] for day in days)
            and all(len(week.sessions) <= answers["desired_sessions"] for week in weeks)
            and all(load > 0 for load in loads(weeks, rows) if load))


def review(answers, weeks, rows, outcomes):
    week = weeks[0]
    cutoff = week.start + timedelta(days=7) - timedelta(days=1)
    results = {session.day: "réalisée" for session in week.sessions}
    for session, outcome in zip(week.sessions, outcomes):
        results[session.day] = outcome
    entries = {session.day: {"effort": "Difficile"} for session in week.sessions if results[session.day] == "écourtée"}
    context = revision_context(weeks, rows, 0, cutoff, answers["date"], results, entries)
    passages = find_revision_passages(answers["level"], answers["distance"], results.values())
    reference_choice = "recovery" if sum(value != "réalisée" for value in results.values()) > 1 else "ease"
    data = {"outcomes": list(results.values()), "rules_choice": reference_choice,
            "following_week_before": loads(weeks, rows)[1],
            "following_week_rules": context["charges_apres_adaptation"][reference_choice][0]}
    started = perf_counter()
    try:
        proposal = ask_revision(context, passages)
        result, result_rows = apply_proposal(weeks, rows, 0, cutoff, proposal.change)
    except (OSError, ValueError, KeyError, TypeError) as error:
        data.update(error=str(error), following_week_runai=data["following_week_before"])
    else:
        data.update(ollama=proposal.model_dump(), following_week_runai=loads(result, result_rows)[1],
                    unchanged_review_week=result[0] == week and (rows is None or result_rows[0] == rows[0]),
                    examples=changes(weeks, rows, result, result_rows)[:2])
    data["seconds"] = round(perf_counter() - started, 3)
    return data


def run_case(index, scenario):
    name, level, distance, km, current, desired, days, easy, record = scenario
    parameters = dict(records={distance: record} if record else {}, intent="improve" if record else "finish",
                      target_seconds=record - 60 if record else None, weekly_km=km,
                      current_sessions=current, desired_sessions=desired, recent_easy_minutes=easy)
    race = START + timedelta(days=days)
    answers = parameters | {"level": level, "distance": distance, "date": race}
    start = perf_counter()
    preview = propose_program(level, distance, race, today=START, **parameters)
    rows = weekly_distances(preview.weeks, km, current) if level == "experienced" and km >= MIN_DISTANCE_KM else None
    weeks = fit_quality_to_distance(preview.weeks, rows) if rows is not None else preview.weeks
    rules_seconds = perf_counter() - start
    raw = {}
    def capture(context, schema):
        started = perf_counter()
        try:
            raw["proposal"] = request_plan(context, schema)
            return raw["proposal"]
        finally:
            raw["seconds"] = round(perf_counter() - started, 3)
    start = perf_counter()
    final, final_rows, error = plan_with_fallback(answers, weeks, rows, generate=capture)
    full_seconds = perf_counter() - start
    differences = changes(weeks, rows, final, final_rows)
    output = {"id": index, "scenario": name, "unit": "seconds" if rows is None else "tenths_km",
              "sessions": sum(len(week.sessions) for week in weeks),
              "rules": {"seconds": round(rules_seconds, 6), "calendar_ok": valid_calendar(weeks, rows, answers),
                        "weekly_load": loads(weeks, rows)},
              "ollama": raw | {"accepted": error is None, "error": str(error) if error else None},
              "runai": {"seconds": round(full_seconds + rules_seconds, 3),
                        "source": "ollama" if error is None else "rules",
                        "calendar_ok": valid_calendar(final, final_rows, answers),
                        "weekly_load": loads(final, final_rows), "changed_sessions": len(differences),
                        "examples": differences[:2]}}
    if index in REVIEWS:
        output["revision"] = review(answers, weeks, rows, REVIEWS[index])
    if index == 1:
        fallback, fallback_rows, rejected = plan_with_fallback(answers, weeks, rows, generate=over_budget_example)
        output["synthetic_rejection"] = {"rejected": rejected is not None, "reason": str(rejected),
                                         "reference_preserved": fallback == weeks and fallback_rows == rows}
    return output


if __name__ == "__main__":
    results = []
    for i, scenario in enumerate(SCENARIOS, 1):
        result = run_case(i, scenario)
        results.append(result)
        print(json.dumps(result, ensure_ascii=True), flush=True)
    print(json.dumps({"total": len(results), "model": os.getenv("RUNAI_OLLAMA_MODEL", "qwen3:1.7b"),
                      "accepted": sum(r["ollama"]["accepted"] for r in results),
                      "different": sum(r["runai"]["changed_sessions"] > 0 for r in results),
                      "valid_rules": sum(r["rules"]["calendar_ok"] for r in results),
                      "valid_runai": sum(r["runai"]["calendar_ok"] for r in results),
                      "median_rules_ms": round(1000 * median(r["rules"]["seconds"] for r in results), 3),
                      "median_runai_s": median(r["runai"]["seconds"] for r in results),
                      "median_ollama_s": median(r["ollama"]["seconds"] for r in results if "seconds" in r["ollama"])}),
          flush=True)
