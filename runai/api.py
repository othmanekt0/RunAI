import os
from secrets import token_urlsafe
from datetime import date
from typing import Annotated, Literal, Self
from uuid import UUID, uuid4

import psycopg
from fastapi import FastAPI, HTTPException, status
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field, model_validator
from psycopg.types.json import Jsonb

from runai.preparation import GoalAssessment, assess_goal
from runai.races import Race, load_catalog
from runai.targets import target_record_error
from runai.baseline import baseline_error
from runai import workspace_store
from runai.program_revision import ask_revision
from runai.revision_workflow import prepare_revision

app = FastAPI(title="RunAI")

RecordDistance = Literal["5k", "10k", "15k", "half", "marathon"]
RecordSeconds = Annotated[int, Field(strict=True, gt=0)]

class RecentReference(BaseModel):
    distance: RecordDistance
    seconds: RecordSeconds
    date: date


class RunnerProfile(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    level: Literal["beginner", "experienced"]
    personal_records_seconds: dict[RecordDistance, RecordSeconds] = Field(default_factory=dict)
    weekly_km: float | None = Field(default=None, ge=0, le=300)
    recent_long_km: float | None = Field(default=None, ge=0.5, le=50)
    desired_sessions: int | None = Field(default=None, ge=1, le=7)
    current_sessions: int | None = Field(default=None, ge=0, le=7)
    recent_easy_minutes: Literal[0, 10, 20, 30] | None = None
    running_pain: bool = False
    recent_reference: RecentReference | None = None

    @model_validator(mode="after")
    def check_reference_date(self) -> Self:
        from runai.preparation import local_today

        if self.recent_reference and self.recent_reference.date > local_today():
            raise ValueError("La date du chrono de référence ne peut pas être dans le futur.")
        error = baseline_error(self.weekly_km, self.current_sessions, self.recent_easy_minutes)
        if error:
            raise ValueError(error)
        return self


class RaceGoal(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    distance: Literal["5k", "10k", "half", "marathon"]
    race_date: date
    intent: Literal["finish", "target_time", "improve"] | None = None
    target_minutes: int | None = Field(default=None, gt=0, le=1440)
    target_seconds: int | None = Field(default=None, strict=True, gt=0, le=86400)
    location: str | None = Field(default=None, max_length=300)
    course_notes: str | None = Field(default=None, max_length=1000)
    event_id: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def normalize_target(self) -> Self:
        if self.target_minutes is not None:
            legacy_seconds = self.target_minutes * 60
            if self.target_seconds is not None and self.target_seconds != legacy_seconds:
                raise ValueError("Les deux représentations du temps cible doivent correspondre.")
            self.target_seconds = legacy_seconds
        return self


class Onboarding(BaseModel):
    profile: RunnerProfile
    goal: RaceGoal

    @model_validator(mode="after")
    def check_goal_and_experience(self) -> Self:
        if self.profile.level == "beginner" and (
            self.profile.personal_records_seconds or self.goal.intent == "improve"
        ):
            raise ValueError("Les records et l’objectif de progression sont réservés au parcours expérimenté.")
        if self.goal.intent == "target_time" and self.goal.target_seconds is None:
            raise ValueError("Un objectif chronométré nécessite un temps cible.")
        if self.goal.intent == "finish" and self.goal.target_seconds is not None:
            raise ValueError("Un objectif de finir ne contient pas de temps cible.")
        target_error = target_record_error(
            self.profile.level, self.goal.distance, self.goal.target_seconds,
            self.profile.personal_records_seconds, intent=self.goal.intent,
        )
        if target_error:
            raise ValueError(target_error)
        assessment = assess_goal(
            self.profile.level, self.goal.distance, self.goal.race_date, self.goal.target_seconds
        )
        if assessment.date_error:
            raise ValueError(assessment.date_error)
        return self


class CreatedRunner(BaseModel):
    id: UUID
    assessment: GoalAssessment
    resume_code: str


@app.get("/races")
def get_races():
    return load_catalog()


@app.post("/runners", response_model=CreatedRunner, status_code=status.HTTP_201_CREATED)
def create_runner(onboarding: Onboarding) -> CreatedRunner:
    selected_event = None
    if onboarding.goal.event_id:
        selected_event = next(
            (Race.from_dict(value) for value in load_catalog()["races"]
             if value["id"] == onboarding.goal.event_id),
            None,
        )
        if selected_event is None:
            raise HTTPException(status_code=422, detail="Cette course est indisponible. Relance la recherche.")
        if (
            onboarding.goal.distance not in selected_event.distances
            or not selected_event.start_date <= onboarding.goal.race_date <= selected_event.end_date
        ):
            raise HTTPException(status_code=422, detail="La date ou la distance ne correspond pas à la course choisie.")
    assessment = assess_goal(
        onboarding.profile.level,
        onboarding.goal.distance,
        onboarding.goal.race_date,
        onboarding.goal.target_seconds,
    )
    if assessment.date_error:
        raise HTTPException(status_code=422, detail=assessment.date_error)
    goal_data = onboarding.goal.model_dump(mode="json")
    if selected_event:
        goal_data["event"] = selected_event.to_dict()
        place = " → ".join(selected_event.cities) or selected_event.name
        goal_data["location"] = f"{place}, {selected_event.country}"
    goal_data["assessment"] = jsonable_encoder(assessment)
    runner_id = uuid4()
    resume_secret = token_urlsafe(32)
    try:
        with connect_database() as connection:
            connection.execute(
                "INSERT INTO runners (id, profile, goal) VALUES (%s, %s, %s)",
                (
                    runner_id,
                    Jsonb(onboarding.profile.model_dump(mode="json") | {"_resume_digest": workspace_store.token_digest(resume_secret)}),
                    Jsonb(goal_data),
                ),
            )
    except psycopg.OperationalError as error:
        raise HTTPException(
            status_code=503, detail="La base de données est indisponible."
        ) from error

    return CreatedRunner(id=runner_id, assessment=assessment, resume_code=f"{runner_id}.{resume_secret}")

def connect_database():
    database_url = os.getenv("RUNAI_DATABASE_URL", "postgresql://runai:runai_local@127.0.0.1:5432/runai")
    return psycopg.connect(database_url, connect_timeout=5)


@app.get("/workspace")
def read_workspace(authorization: workspace_store.Authorization = None):
    try:
        with connect_database() as connection:
            return workspace_store.get_workspace(connection, authorization)
    except psycopg.OperationalError as error:
        raise HTTPException(503, "La base de données est indisponible.") from error


@app.put("/workspace/plan")
def write_plan(plan: workspace_store.ActivePlan, authorization: workspace_store.Authorization = None):
    try:
        with connect_database() as connection:
            workspace_store.save_plan(connection, authorization, plan)
    except psycopg.OperationalError as error:
        raise HTTPException(503, "La base de données est indisponible.") from error
    return {"saved": True}


@app.put("/workspace/activities/{day}")
def write_activity(day: date, activity: workspace_store.Activity, authorization: workspace_store.Authorization = None):
    try:
        with connect_database() as connection:
            workspace_store.save_activity(connection, authorization, day, activity)
    except psycopg.errors.UniqueViolation as error:
        raise HTTPException(409, "Cette capture est déjà associée à une autre date.") from error
    except psycopg.OperationalError as error:
        raise HTTPException(503, "La base de données est indisponible.") from error
    return {"saved": True}


@app.post("/workspace/revision-proposals", status_code=status.HTTP_201_CREATED)
def generate_revision(criteria: workspace_store.RevisionRequest,
                      authorization: workspace_store.Authorization = None):
    def snapshot():
        with connect_database() as connection:
            return workspace_store.revision_snapshot(connection, authorization, criteria)

    def generate(context, passages):
        try:
            return ask_revision(context, passages)
        except (OSError, ValueError, TypeError, KeyError) as error:
            raise HTTPException(502, "Ollama n’a pas fourni de proposition exploitable.") from error

    def save(proposal, evidence):
        with connect_database() as connection:
            return workspace_store.store_revision_draft(connection, authorization, criteria, proposal, evidence)

    try:
        return prepare_revision(snapshot, generate, save)
    except psycopg.OperationalError as error:
        raise HTTPException(503, "La base de données est indisponible.") from error


@app.get("/workspace/revision-proposals/{draft_id}")
def read_revision(draft_id: UUID, authorization: workspace_store.Authorization = None):
    try:
        with connect_database() as connection:
            _, (_, goal, _) = workspace_store.authorized_runner(connection, authorization)
            draft = goal.get("revision_draft")
            if not draft or draft["id"] != str(draft_id):
                raise HTTPException(404, "Proposition introuvable.")
            return {key: draft[key] for key in ("id", "plan", "proposal", "sources")}
    except psycopg.OperationalError as error:
        raise HTTPException(503, "La base de données est indisponible.") from error


@app.post("/workspace/revision-proposals/{draft_id}/decision")
def decide_revision(draft_id: UUID, decision: workspace_store.RevisionDecision,
                    authorization: workspace_store.Authorization = None):
    try:
        with connect_database() as connection:
            return workspace_store.decide_revision(connection, authorization, draft_id, decision)
    except psycopg.OperationalError as error:
        raise HTTPException(503, "La base de données est indisponible.") from error
