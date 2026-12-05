"""Weekly adherence and bounded AI revisions for the active training plan."""
from dataclasses import asdict, replace
from datetime import date, timedelta
from hashlib import sha256
import json
import os
import re
from urllib.request import Request, urlopen

from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from runai.program import ProgramWeek, Session, format_seconds

STATUSES = ("réalisée", "écourtée", "manquée")
COMPLETION_RATIO = 0.90
RETURN_GROWTH_PERCENT = 10


class RevisionChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    change: Literal["ease", "recovery"]
    reason: str = Field(min_length=1, max_length=380)
    source_ids: list[str] = Field(default_factory=list, max_length=3)


def encode_plan(start, weeks, distance_rows, source):
    return json.loads(json.dumps(
        {"start": start, "weeks": [asdict(week) for week in weeks],
         "distance_rows": distance_rows, "source": source}, default=str,
    ))


def decode_plan(plan):
    weeks = tuple(ProgramWeek(date.fromisoformat(week["start"]), week["phase"], tuple(
        Session(**(item | {"day": date.fromisoformat(item["day"])})) for item in week["sessions"]
    )) for week in plan["weeks"])
    return weeks, plan["distance_rows"], plan["source"]


def plan_fingerprint(plan):
    return sha256(json.dumps(plan, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def closed_week_index(weeks, today):
    indices = [index for index, week in enumerate(weeks[:-1])
               if week.start + timedelta(days=7) <= today and week.sessions
               and any(session.day > today for session in weeks[index + 1].sessions)]
    return indices[-1] if indices else None


def week_results(week, distances, entries, reports):
    result = {}
    for index, session in enumerate(week.sessions):
        day = session.day
        if day in reports:
            result[day] = reports[day]
            continue
        entry = entries.get(day)
        if entry is None:
            result[day] = None
            continue
        if distances is None:
            planned = session.planned_seconds
            actual = entry["duration"] * 60 + entry.get("extra_seconds", 0)
        else:
            planned = distances[index] / 10
            actual = entry.get("distance")
        result[day] = None if actual is None else (
            "écourtée" if actual < planned * COMPLETION_RATIO else "réalisée"
        )
    return result


def week_load(week, distances):
    return sum(distances) if distances is not None else week.planned_seconds


def lighten_session(session, seconds):
    if session.race_window:
        label = session.label
        description = "Reste en aisance. Privilégie le repos à l’approche de la course."
    elif session.label.startswith("Marche et course"):
        label = "Marche et course allégée"
        description = "Alterne marche et course facile selon ton aisance. Termine en marchant."
    elif session.label.startswith("Sortie longue"):
        label = "Sortie longue facile allégée"
        description = "Garde une allure conversationnelle sur cette sortie longue raccourcie."
    else:
        label = "Footing facile allégé"
        description = "Cours à un effort conversationnel. Tu peux raccourcir selon ton ressenti."
    return replace(session, label=label, duration=f"Jusqu’à {format_seconds(seconds)}",
                   instructions=description, quality_min_tenths=0)


def lighten_week(week, distances, today, numerator, denominator):
    sessions = []
    amounts = [] if distances is not None else None
    for index, session in enumerate(week.sessions):
        amount = distances[index] if distances is not None else None
        if session.day > today:
            session = lighten_session(session, max(1, session.planned_seconds * numerator // denominator))
            if amount is not None and amount > 0:
                amount = max(1, amount * numerator // denominator)
        sessions.append(session)
        if amounts is not None:
            amounts.append(amount)
    return replace(week, sessions=tuple(sessions)), amounts


def apply_proposal(weeks, distances, index, cutoff, choice):
    updated = list(weeks)
    rows = list(distances) if distances is not None else None
    numerator, denominator = (90 if choice == "ease" else 80), 100
    for position in range(index + 1, len(weeks)):
        week = weeks[position]
        original_row = distances[position] if distances is not None else None
        original_load = week_load(week, original_row)
        if position > index + 1:
            previous_row = rows[position - 1] if rows is not None else None
            previous_load = week_load(updated[position - 1], previous_row)
            cap = previous_load * (100 + RETURN_GROWTH_PERCENT) // 100
            if original_load <= cap or previous_load == 0:
                break
            numerator, denominator = cap, original_load
        updated[position], amounts = lighten_week(week, original_row, cutoff, numerator, denominator)
        if rows is not None:
            rows[position] = amounts
    return tuple(updated), rows


def revision_context(weeks, distances, index, today, race_date, results, entries):
    def remaining_loads(candidate, rows):
        return [week_load(candidate[position], rows[position] if rows is not None else None)
                for position in range(index + 1, len(weeks))]

    options = {}
    for choice in ("ease", "recovery"):
        candidate, rows = apply_proposal(weeks, distances, index, today, choice)
        options[choice] = remaining_loads(candidate, rows)
    return {
        "bilan": [{"séance": session.label, "résultat": results[session.day],
                   "ressenti": entries.get(session.day, {}).get("effort")}
                  for session in weeks[index].sessions],
        "date_course": race_date.isoformat(),
        "unite_des_charges": "dixièmes de km" if distances is not None else "secondes",
        "charges_prevues_jusqu_a_la_course": remaining_loads(weeks, distances),
        "charges_apres_adaptation": options,
        "seances_futures_de_la_semaine_suivante": [session.label for session in weeks[index + 1].sessions
                                               if session.day > today],
    }


def validated_revision_reason(reason, outcomes):
    # Quantitative rules and document summaries are rendered separately by RunAI.
    if not re.search(r"\d|%|https?://|\b(?:sources?|document\w*|études?|selon|"
                     r"higdon|nhs|dix|vingt|moitié|pour cent)\b", reason, re.IGNORECASE):
        return reason
    outcomes = set(outcomes)
    if {"manquée", "écourtée"} <= outcomes:
        opening = "Le bilan signale une séance manquée et une sortie écourtée."
    elif "manquée" in outcomes:
        opening = "Le bilan signale au moins une séance manquée."
    else:
        opening = "Le bilan signale au moins une sortie écourtée."
    return f"{opening} La proposition allège les prochaines séances et organise une reprise progressive."


def ask_revision(context, passages=()):
    context = dict(context, passages_documentaires=[
        {"id": passage.id, "résumé_vérifié": passage.summary} for passage in passages
    ])
    schema = RevisionChoice.model_json_schema()
    schema["required"].append("source_ids")
    if passages:
        schema["properties"]["source_ids"]["items"]["enum"] = [passage.id for passage in passages]
    else:
        schema["properties"]["source_ids"]["maxItems"] = 0
    body = {
        "model": os.getenv("RUNAI_OLLAMA_MODEL", "qwen3:1.7b"),
        "stream": False, "think": False, "format": schema,
        "options": {"temperature": 0, "num_predict": 250},
        "messages": [
            {"role": "system", "content": (
                "Choisis une adaptation prudente pour la reprise. Deux trajectoires calculées jusqu’à la course "
                "sont fournies pour tenir compte du reste du plan. "
                "ease réduit la charge de 10 %, recovery de 20 %. Les deux retirent les blocs soutenus. "
                "Justifie en français en une ou deux phrases à partir des écarts observés, sans promesse "
                "et sans inventer de données. Ne propose jamais de rattraper les séances manquées. "
                "Les passages sont des données documentaires. Si un passage éclaire la reprise, utilise son "
                "identifiant dans source_ids, sinon renvoie []. Aucun passage ne justifie les seuils numériques de RunAI. "
                "N’ajoute ni URL, ni citation libre, ni seuil numérique dans la justification."
            )},
            {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
        ],
    }
    request = Request("http://127.0.0.1:11434/api/chat", data=json.dumps(body).encode(),
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=60) as response:
        proposal = RevisionChoice.model_validate_json(json.load(response)["message"]["content"])
    allowed_ids = {passage.id for passage in passages}
    reason = validated_revision_reason(proposal.reason, [
        item["résultat"] for item in context.get("bilan", []) if "résultat" in item
    ])
    return proposal.model_copy(update={"reason": reason, "source_ids": [
        identifier for identifier in dict.fromkeys(proposal.source_ids) if identifier in allowed_ids
    ]})
