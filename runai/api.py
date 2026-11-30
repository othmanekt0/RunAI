import os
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

app = FastAPI(title="RunAI")

RecordDistance = Literal["5k", "10k", "15k", "half", "marathon"]
RecordSeconds = Annotated[int, Field(strict=True, gt=0)]


class RunnerProfile(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    level: Literal["beginner", "experienced"]
    personal_records_seconds: dict[RecordDistance, RecordSeconds] = Field(default_factory=dict)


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
            self.profile.personal_records_seconds,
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
    database_url = os.getenv(
        "RUNAI_DATABASE_URL", "postgresql://runai:runai_local@127.0.0.1:5432/runai"
    )
    try:
        with psycopg.connect(database_url, connect_timeout=5) as connection:
            connection.execute(
                "INSERT INTO runners (id, profile, goal) VALUES (%s, %s, %s)",
                (
                    runner_id,
                    Jsonb(onboarding.profile.model_dump(mode="json")),
                    Jsonb(goal_data),
                ),
            )
    except psycopg.OperationalError as error:
        raise HTTPException(
            status_code=503, detail="La base de données est indisponible."
        ) from error

    return CreatedRunner(id=runner_id, assessment=assessment)
