"""Versioned planning rules for first-time runners.

These application thresholds combine published programme durations.
They do not predict an individual's race performance or readiness.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

RULE_VERSION = "beginner-planning-v2-advisory"
APP_TIMEZONE = ZoneInfo("Africa/Casablanca")

DISTANCE_KM = {"5k": 5.0, "10k": 10.0, "half": 21.0975, "marathon": 42.195}
DISTANCE_LABELS = {"5k": "5 km", "10k": "10 km", "half": "semi-marathon", "marathon": "marathon"}
# See README for sources, prerequisites and the composition of these thresholds.
MINIMUM_WEEKS = {"5k": 9, "10k": 17, "half": 21, "marathon": 35}
TARGET_NOTICE = "À confirmer après tes premières séances"


def local_today() -> date:
    return datetime.now(APP_TIMEZONE).date()


@dataclass(frozen=True)
class GoalAssessment:
    rule_version: str
    evaluated_on: date
    available_days: int
    minimum_weeks: int | None
    earliest_date: date
    date_error: str | None
    target_status: Literal["not_requested", "needs_reference", "not_assessed"]
    target_pace_seconds_per_km: float | None
    preparation_warning: str | None = None


def assess_goal(
    level: str,
    distance: str,
    race_date: date,
    target_seconds: int | None = None,
    *,
    today: date | None = None,
) -> GoalAssessment:
    today = today if today is not None else local_today()
    minimum_weeks = MINIMUM_WEEKS[distance] if level == "beginner" else None
    earliest_date = today + timedelta(weeks=minimum_weeks or 0)
    available_days = (race_date - today).days
    date_error = None
    preparation_warning = None
    if race_date < today:
        date_error = (
            f"La date du {race_date:%d/%m/%Y} est déjà passée. "
            f"Choisis une date à partir du {today:%d/%m/%Y}."
        )
    elif race_date < earliest_date:
        weeks, days = divmod(available_days, 7)
        preparation_warning = (
            f"Il reste {weeks} semaine(s) et {days} jour(s) avant cette course. "
            f"Pour débuter sur {DISTANCE_LABELS[distance]}, le repère de planification "
            f"RunAI est de {minimum_weeks} semaines. Le délai est plus court que ce repère. "
            "Tu peux continuer avec cette date. "
            f"Une date à partir du {earliest_date:%d/%m/%Y} laisserait davantage de temps "
            "pour la préparation."
        )

    target_status = "not_requested"
    pace = None
    if target_seconds is not None:
        target_status = "needs_reference" if level == "beginner" else "not_assessed"
        pace = round(target_seconds / DISTANCE_KM[distance], 2)
    return GoalAssessment(
        rule_version=RULE_VERSION,
        evaluated_on=today,
        available_days=available_days,
        minimum_weeks=minimum_weeks,
        earliest_date=earliest_date,
        date_error=date_error,
        target_status=target_status,
        target_pace_seconds_per_km=pace,
        preparation_warning=preparation_warning,
    )
