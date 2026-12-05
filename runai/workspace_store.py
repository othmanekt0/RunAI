"""Authenticated storage for an active calendar and its activity journal."""
from dataclasses import asdict
from hashlib import sha256
from hmac import compare_digest
from uuid import UUID, uuid4
import base64
from io import BytesIO
from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import Header, HTTPException
from PIL import Image
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, model_validator

from runai.preparation import APP_TIMEZONE, local_today
from runai.program_revision import (
    apply_proposal, closed_week_index, decode_plan, encode_plan, plan_fingerprint, revision_context, week_results,
)
from runai.revision_sources import cited_passages, find_revision_passages


class Workout(BaseModel):
    day: date
    label: str = Field(min_length=1, max_length=120)
    duration: str = Field(pattern=r"^(?:Jusqu’à )?\d+ min(?: \d+ s)?$")
    instructions: str = Field(max_length=2000)
    quality_min_tenths: int = Field(ge=0)
    race_window: bool


class Week(BaseModel):
    start: date
    phase: str = Field(max_length=120)
    sessions: list[Workout] = Field(max_length=3)


class ActivePlan(BaseModel):
    start: date
    source: Literal["reference", "llm", "revision"]
    weeks: list[Week] = Field(max_length=120)
    distance_rows: list[list[Annotated[int, Field(ge=0, le=3000)]]] | None = None

    @model_validator(mode="after")
    def check_rows(self):
        if self.distance_rows is not None and (
            len(self.weeks) != len(self.distance_rows)
            or any(len(week.sessions) != len(row) for week, row in zip(self.weeks, self.distance_rows))
        ):
            raise ValueError("Les distances ne correspondent pas aux séances.")
        return self


class RevisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base: str = Field(pattern=r"^[a-f0-9]{64}$")
    week: date
    cutoff: date
    reports: dict[date, Literal["réalisée", "écourtée", "manquée"]] = Field(max_length=3)


class RevisionDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accept: bool = Field(strict=True)


class Activity(BaseModel):
    distance: float | None = Field(default=None, ge=0.01, le=300)
    duration: int = Field(ge=0, le=1440)
    extra_seconds: int = Field(default=0, ge=0, le=59)
    effort: Literal["Facile", "Modérée", "Difficile", "Très difficile"]
    note: str = Field(default="", max_length=1000)
    image: str | None = Field(default=None, max_length=13981016)

    @model_validator(mode="after")
    def check_activity(self):
        if not 0 < self.duration * 60 + self.extra_seconds <= 86400:
            raise ValueError("La durée doit être comprise entre une seconde et 24 heures.")
        if self.image is not None:
            image = base64.b64decode(self.image, validate=True)
            if len(image) > 10 * 1024 * 1024:
                raise ValueError("La capture dépasse 10 Mo.")
            try:
                with Image.open(BytesIO(image)) as decoded:
                    decoded.verify()
            except (OSError, Image.DecompressionBombError) as error:
                raise ValueError("La capture ne peut pas être lue.") from error
        return self


Authorization = Annotated[str | None, Header()]


def token_digest(secret):
    return sha256(secret.encode()).hexdigest()


def authorized_runner(connection, authorization, *, lock=False):
    denied = HTTPException(401, "Code de reprise invalide.")
    try:
        scheme, token = (authorization or "").split(" ", 1)
        identity, secret = token.split(".", 1)
        if scheme.lower() != "bearer" or not 32 <= len(secret) <= 100:
            raise ValueError
        runner_id = UUID(identity)
    except ValueError:
        raise denied from None
    query = "SELECT profile, goal, created_at FROM runners WHERE id = %s"
    if lock:
        query += " FOR UPDATE"
    row = connection.execute(query, (runner_id,)).fetchone()
    if row is None or not compare_digest(row[0].get("_resume_digest", ""), token_digest(secret)):
        raise denied
    return runner_id, row


def ensure_activities(connection):
    if connection.execute("SELECT to_regclass('runner_activities')").fetchone()[0] is not None:
        return
    connection.execute("SELECT pg_advisory_xact_lock(501203)")
    connection.execute("""
        CREATE TABLE IF NOT EXISTS runner_activities (
            runner_id UUID NOT NULL REFERENCES runners(id) ON DELETE CASCADE,
            day DATE NOT NULL,
            activity JSONB NOT NULL,
            capture_digest TEXT,
            PRIMARY KEY (runner_id, day),
            UNIQUE (runner_id, capture_digest)
        )
    """)


def get_workspace(connection, authorization):
    runner_id, (profile, goal, created_at) = authorized_runner(connection, authorization)
    ensure_activities(connection)
    rows = connection.execute(
        "SELECT day, activity FROM runner_activities WHERE runner_id = %s ORDER BY day", (runner_id,)
    ).fetchall()
    return {
        "id": runner_id, "profile": {key: value for key, value in profile.items() if key != "_resume_digest"},
        "goal": {key: value for key, value in goal.items() if key not in ("active_plan", "plan_revisions", "revision_draft", "revision_decisions")},
        "start": created_at.astimezone(APP_TIMEZONE).date(),
        "plan": goal.get("active_plan"),
        "reviewed_weeks": [revision["week"] for revision in goal.get("plan_revisions", [])],
        "activities": {day.isoformat(): activity for day, activity in rows},
    }


def save_plan(connection, authorization, plan):
    runner_id, (_, goal, _) = authorized_runner(connection, authorization, lock=True)
    if active := goal.get("active_plan"):
        start = date.fromisoformat(active["start"])
        ensure_activities(connection)
        has_activity = connection.execute(
            "SELECT 1 FROM runner_activities WHERE runner_id = %s AND day >= %s LIMIT 1",
            (runner_id, start),
        ).fetchone()
        if goal.get("plan_revisions") or has_activity or start + timedelta(days=7) <= local_today():
            raise HTTPException(409, "Ce programme est déjà en cours. Utilise le bilan pour l’adapter.")
    race = date.fromisoformat(goal["race_date"])
    days = [session.day for week in plan.weeks for session in week.sessions]
    if len(set(days)) != len(days) or any(not plan.start <= day < race for day in days):
        raise HTTPException(422, "Certaines séances sont hors du calendrier de préparation.")
    connection.execute("UPDATE runners SET goal = jsonb_set(goal - 'revision_draft', '{active_plan}', %s) WHERE id = %s",
                       (Jsonb(plan.model_dump(mode="json")), runner_id))


def save_activity(connection, authorization, day, activity):
    runner_id, _ = authorized_runner(connection, authorization, lock=True)
    ensure_activities(connection)
    if not date(1900, 1, 1) <= day <= local_today():
        raise HTTPException(422, "La date de l’activité est hors limites.")
    image = base64.b64decode(activity.image) if activity.image else None
    digest = sha256(image).hexdigest() if image else None
    payload = activity.model_dump(mode="json") | {"digest": digest}
    connection.execute("""
        INSERT INTO runner_activities (runner_id, day, activity, capture_digest)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (runner_id, day) DO UPDATE
        SET activity = EXCLUDED.activity, capture_digest = EXCLUDED.capture_digest
    """, (runner_id, day, Jsonb(payload), digest))


def revision_snapshot(connection, authorization, criteria, *, lock=False):
    runner_id, (profile, goal, _) = authorized_runner(connection, authorization, lock=lock)
    today = local_today()
    active = goal.get("active_plan")
    history = goal.get("plan_revisions", [])
    if (active is None or plan_fingerprint(active) != criteria.base or criteria.cutoff != today
            or any(record["week"] == criteria.week.isoformat() for record in history)):
        raise HTTPException(409, "Le plan a changé ou cette semaine a déjà été révisée.")
    weeks, rows, _ = decode_plan(active)
    index = closed_week_index(weeks, today)
    if index is None or weeks[index].start != criteria.week:
        raise HTTPException(422, "Aucune semaine terminée avec des séances à adapter.")
    week = weeks[index]
    ensure_activities(connection)
    entries = dict(connection.execute(
        "SELECT day, activity FROM runner_activities WHERE runner_id = %s AND day = ANY(%s)",
        (runner_id, [session.day for session in week.sessions]),
    ).fetchall())
    amounts = rows[index] if rows is not None else None
    automatic = week_results(week, amounts, entries, {})
    if any(day not in automatic or automatic[day] is not None for day in criteria.reports):
        raise HTTPException(409, "Les activités de la semaine ont changé. Recharge le bilan.")
    results = week_results(week, amounts, entries, criteria.reports)
    if None in results.values():
        raise HTTPException(422, "Confirme les séances non renseignées avant de demander une adaptation.")
    if all(value == "réalisée" for value in results.values()):
        raise HTTPException(422, "La semaine a été respectée. Aucune adaptation nécessaire.")
    passages = find_revision_passages(profile["level"], goal["distance"], results.values())
    context = revision_context(weeks, rows, index, today, date.fromisoformat(goal["race_date"]), results, entries)
    evidence = plan_fingerprint({
        "context": context,
        "entries": {day.isoformat(): {key: entry.get(key) for key in ("distance", "duration", "extra_seconds", "effort")}
                    for day, entry in entries.items()},
    })
    return runner_id, goal, weeks, rows, index, results, passages, context, evidence


def store_revision_draft(connection, authorization, criteria, proposal, evidence):
    runner_id, goal, weeks, rows, index, results, passages, _, current_evidence = revision_snapshot(
        connection, authorization, criteria, lock=True,
    )
    if evidence != current_evidence:
        raise HTTPException(409, "Le bilan a changé pendant la génération.")
    citations = cited_passages(passages, proposal.source_ids)
    if {citation.id for citation in citations} != set(proposal.source_ids):
        raise HTTPException(422, "Les sources ne correspondent pas au bilan.")
    updated, updated_rows = apply_proposal(weeks, rows, index, criteria.cutoff, proposal.change)
    draft = {
        "id": str(uuid4()),
        "criteria": criteria.model_dump(mode="json"),
        "evidence": evidence,
        "plan": encode_plan(date.fromisoformat(goal["active_plan"]["start"]), updated, updated_rows, "revision"),
        "proposal": proposal.model_dump(),
        "sources": [asdict(citation) for citation in citations],
        "results": {day.isoformat(): value for day, value in results.items()},
    }
    connection.execute("UPDATE runners SET goal = jsonb_set(goal, '{revision_draft}', %s) WHERE id = %s",
                       (Jsonb(draft), runner_id))
    return {key: draft[key] for key in ("id", "plan", "proposal", "sources")}


def decide_revision(connection, authorization, draft_id, decision):
    runner_id, (_, goal, _) = authorized_runner(connection, authorization, lock=True)
    draft = goal.get("revision_draft")
    if not draft or draft["id"] != str(draft_id):
        raise HTTPException(409, "Cette proposition n’est plus disponible.")
    outcome = {"id": draft["id"], "week": draft["criteria"]["week"],
               "decision": "accepted" if decision.accept else "declined", "decided_on": local_today().isoformat()}
    updates = {"revision_decisions": [*goal.get("revision_decisions", []), outcome]}
    if decision.accept:
        criteria = RevisionRequest.model_validate(draft["criteria"])
        *_, current_evidence = revision_snapshot(connection, authorization, criteria)
        if current_evidence != draft["evidence"]:
            raise HTTPException(409, "Le bilan a changé. Génère une nouvelle proposition.")
        history = [*goal.get("plan_revisions", []), {
            "id": draft["id"], "week": criteria.week.isoformat(), "previous_plan": goal["active_plan"],
            "proposal": draft["proposal"], "sources": draft["sources"], "results": draft["results"],
        }]
        updates.update(active_plan=draft["plan"], plan_revisions=history)
    connection.execute("UPDATE runners SET goal = (goal - 'revision_draft') || %s WHERE id = %s",
                       (Jsonb(updates), runner_id))
    return {"decision": outcome["decision"], "plan": draft["plan"] if decision.accept else None}
