"""Generate structured training proposals with the local Ollama model."""
import json
import os
from dataclasses import replace
from typing import Literal
from urllib.request import Request, urlopen

from pydantic import BaseModel, ConfigDict, Field

from runai.preparation import assess_goal
from runai.program import format_seconds


class DraftSettings(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    easy_minutes: int = Field(ge=10, le=50)
    long_minutes: int = Field(ge=10, le=120)
    progression_minutes: int = Field(ge=0, le=5)
    quality_after_weeks: int = Field(ge=2, le=12)


def request_settings(context, schema):
    request = Request(
        "http://127.0.0.1:11434/api/chat",
        data=json.dumps({
            "model": os.getenv("RUNAI_OLLAMA_MODEL", "qwen3:1.7b"),
            "stream": False, "think": False, "format": schema,
            "options": {"temperature": 0, "num_predict": 200},
            "messages": [
                {"role": "system", "content": (
                    "Choisis les paramètres d'un brouillon prudent de course à pied. "
                    "La durée longue initiale doit respecter les bornes reçues. "
                    "Le footing facile doit respecter les bornes reçues et rester au plus "
                    "égal à la durée longue initiale. Limite la progression aux bornes reçues. "
                    "Ne déduis pas la charge actuelle des anciens records."
                )},
                {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
            ],
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=60) as response:
        return json.loads(json.load(response)["message"]["content"])


def draft_settings(answers, runs=None, longest=None, *, weekly_km, today, generate=request_settings):
    desired = answers.get("desired_sessions")
    if (answers["level"] != "experienced" or not 0 <= weekly_km <= 300
            or (runs is not None and not 1 <= runs <= 7)
            or (longest is not None and not 10 <= longest <= 300)
            or (runs is None and not (desired and 1 <= desired <= 7))):
        raise ValueError("Le kilométrage et la fréquence sont nécessaires.")
    # Without a measured long run, bound the suggestion without inventing training history.
    maximum = min(longest, 120) if longest is not None else (25 if weekly_km < 15 else 40)
    minimum = max(10, (maximum * 7 + 9) // 10)
    easy_minimum = min(35, max(10, (maximum + 1) // 2))
    conservative = runs is None or longest is None or runs < 3 or longest < 45
    growth = 2 if conservative or weekly_km < 15 else 5
    readiness = 4 if conservative else 2
    assessment = assess_goal(answers["level"], answers["distance"], answers["date"], today=today)
    context = {
        "objectif": answers["intent"], "distance": answers["distance"],
        "date": answers["date"].isoformat(), "jours_restants": assessment.available_days,
        "chrono_cible_secondes": answers.get("target_seconds"),
        "records_secondes": answers.get("records", {}),
        "sorties_par_semaine_recentes": runs, "plus_longue_sortie_recente_minutes": longest,
        "kilometres_par_semaine_en_moyenne": weekly_km,
        "seances_souhaitees_par_semaine": answers.get("desired_sessions"),
        "sortie_longue_initiale_min": minimum, "sortie_longue_initiale_max": maximum,
        "footing_facile_min": easy_minimum, "footing_facile_max": min(maximum, 50),
        "progression_max_minutes": growth, "semaines_faciles_min": readiness,
    }
    schema = DraftSettings.model_json_schema()
    for name, bounds in {
        "long_minutes": {"minimum": minimum, "maximum": maximum},
        "easy_minutes": {"minimum": easy_minimum, "maximum": min(maximum, 50)},
        "progression_minutes": {"maximum": growth},
        "quality_after_weeks": {"minimum": readiness},
    }.items():
        schema["properties"][name].update(bounds)
    settings = DraftSettings.model_validate(generate(context, schema))
    if not (minimum <= settings.long_minutes <= maximum
            and easy_minimum <= settings.easy_minutes <= settings.long_minutes
            and settings.progression_minutes <= growth
            and settings.quality_after_weeks >= readiness):
        raise ValueError("Paramètres hors des limites du brouillon.")
    return settings

class PlannedWorkout(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    kind: Literal["easy", "long", "quality", "walk"]
    load: int = Field(gt=0)


class ModelPlan(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    weeks: list[list[PlannedWorkout]]


def request_plan(context, _schema):
    # Per-slot enumerations let Ollama constrain the response during decoding.
    properties = {}
    keys_by_week = []
    for week_number, week in enumerate(context["semaines"], 1):
        keys = []
        for slot_number, slot in enumerate(week["seances"], 1):
            key = f"s{week_number:02d}_{slot_number}"
            keys.append(key)
            slot["id"] = key
            budget = slot["max"]
            options = {slot["min"], budget, (slot["min"] + budget) // 2}
            properties[key] = {"type": "string", "enum": [
                f"{kind}:{load}" for kind in slot["types"]
                for load in sorted(options) if kind != "quality" or load == budget
            ]}
        keys_by_week.append(keys)
    schema = {"type": "object", "properties": properties, "required": list(properties),
              "additionalProperties": False}
    request = Request(
        "http://127.0.0.1:11434/api/chat",
        data=json.dumps({
            "model": os.getenv("RUNAI_OLLAMA_MODEL", "qwen3:1.7b"),
            "stream": False, "think": False, "format": schema,
            "options": {"temperature": 0, "num_predict": 8192},
            "messages": [
                {"role": "system", "content": (
                    "Construis tout le plan de course. Pour chaque identifiant de séance, "
                    "choisis une option du schéma au format type:charge. Remplis chaque identifiant. "
                    "En cas de doute, choisis le niveau bas. Garde la sortie longue au moins aussi "
                    "longue que les footings. Choisis le travail de qualité uniquement si le profil "
                    "et la phase s'y prêtent."
                )},
                {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
            ],
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=180) as response:
        choices = json.loads(json.load(response)["message"]["content"])
    if not isinstance(choices, dict) or choices.keys() != properties.keys():
        raise ValueError("Le modèle n’a pas rempli tous les créneaux.")
    if any(choices[key] not in properties[key]["enum"] for key in properties):
        raise ValueError("Le modèle a renvoyé une option non autorisée.")
    return {"weeks": [[{"kind": kind, "load": int(load)}
                       for kind, load in (choices[key].split(":") for key in keys)]
                      for keys in keys_by_week]}


def prepare_training_context(answers, weeks, distance_rows):
    """Build the structured, deterministic limits supplied to the language model."""
    limits = []
    for index, week in enumerate(weeks):
        slots = []
        for slot, session in enumerate(week.sessions):
            maximum = session.planned_seconds if distance_rows is None else distance_rows[index][slot]
            if session.label == "Marche et course":
                kinds = ["walk"]
            elif session.label == "Sortie longue facile":
                kinds = ["long"]
            elif session.quality_min_tenths or any(word in session.label.lower()
                                                   for word in ("soutenu", "fartlek", "intervalles")):
                kinds = ["easy", "quality"]
            else:
                kinds = ["easy"]
            locked = kinds == ["walk"] or session.race_window
            slots.append({"date": session.day.isoformat(), "types": kinds, "max": maximum,
                          "min": maximum if locked else max(1, (maximum * 9 + 9) // 10)})
        for slot in slots:
            if slot["types"] == ["long"]:
                other_max = max((other["max"] for other in slots if other is not slot), default=0)
                slot["min"] = min(slot["max"], max(slot["min"], other_max))
        limits.append({"phase": week.phase, "seances": slots})
    if not limits or not any(week["seances"] for week in limits):
        raise ValueError("Aucun créneau d’entraînement.")
    if any(slot["max"] < 1 for week in limits for slot in week["seances"]):
        raise ValueError("Un créneau n’a pas de volume exploitable.")
    context = {
        "profil": {key: answers.get(key) for key in ("level", "distance", "intent", "target_seconds",
                    "weekly_km", "current_sessions", "desired_sessions", "recent_long_km",
                    "recent_easy_minutes", "records")},
        "date_course": answers["date"].isoformat(),
        "unite_charge": "secondes" if distance_rows is None else "dixièmes de kilomètre",
        "semaines": limits,
    }
    return context, limits


def validate_training_proposal(weeks, distance_rows, limits, proposal):
    """Validate the generated schema and map accepted values to calendar sessions."""
    plan = ModelPlan.model_validate(proposal)
    validated_weeks = []
    validated_distances = [] if distance_rows is not None else None
    for week, generated, limits_week in zip(weeks, plan.weeks, limits, strict=True):
        sessions = []
        loads = []
        for original, workout, limit in zip(week.sessions, generated, limits_week["seances"], strict=True):
            if (workout.kind not in limit["types"] or not limit["min"] <= workout.load <= limit["max"]
                    or (workout.kind == "quality" and workout.load != limit["max"])):
                raise ValueError("Une séance dépasse les limites du profil.")
            changes = {}
            if workout.kind == "easy" and "quality" in limit["types"]:
                changes.update(label="Footing facile", instructions="Cours à un effort conversationnel.",
                               quality_min_tenths=0)
            if distance_rows is None and workout.kind != "walk" and workout.load != limit["max"]:
                changes["duration"] = f"Jusqu’à {format_seconds(workout.load)}"
            sessions.append(replace(original, **changes))
            loads.append(workout.load)
        if any(workout.kind == "long" and workout.load < max(loads) for workout in generated):
            raise ValueError("La sortie longue doit rester la plus longue de la semaine.")
        validated_weeks.append(replace(week, sessions=tuple(sessions)))
        if validated_distances is not None:
            validated_distances.append(tuple(loads))
    return tuple(validated_weeks), validated_distances


def generate_training_plan(answers, weeks, distance_rows, *, generate=request_plan):
    """Run the LangGraph generation workflow and return only a validated plan."""
    from runai.plan_workflow import run_training_plan_graph

    return run_training_plan_graph(answers, weeks, distance_rows, generate=generate)


def plan_with_fallback(answers, weeks, distance_rows, *, generate=request_plan):
    """Return the proposed calendar or the reference with the rejection reason."""
    try:
        generated, amounts = generate_training_plan(answers, weeks, distance_rows, generate=generate)
    except (OSError, ValueError, KeyError, TypeError) as error:
        return weeks, distance_rows, error
    return generated, amounts, None


def over_budget_example(context, _schema):
    """Synthetic proposal for a reproducible demonstration of the validator."""
    proposal = [[{"kind": slot["types"][0], "load": slot["max"]} for slot in week["seances"]]
                for week in context["semaines"]]
    first = next(week[0] for week in proposal if week)
    first["load"] += 1
    return {"weeks": proposal}
