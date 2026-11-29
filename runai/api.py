import os
from datetime import date
from typing import Literal
from uuid import UUID, uuid4

import psycopg
from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from psycopg.types.json import Jsonb

app = FastAPI(title="RunAI")


class RunnerProfile(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    level: Literal["beginner", "experienced"]
    habits: str | None = Field(default=None, max_length=1000)
    available_days: list[Literal["lun", "mar", "mer", "jeu", "ven", "sam", "dim"]] = Field(
        min_length=1, max_length=7
    )
    session_minutes: int = Field(gt=0, le=1440)
    past_performance: str | None = Field(default=None, max_length=300)

    @field_validator("available_days")
    @classmethod
    def unique_days(cls, days: list[str]) -> list[str]:
        if len(days) != len(set(days)):
            raise ValueError("Chaque jour doit apparaître une seule fois.")
        return days


class RaceGoal(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    distance: Literal["5k", "10k", "half", "marathon"]
    race_date: date
    target_minutes: int | None = Field(default=None, gt=0, le=1440)
    location: str | None = Field(default=None, max_length=300)
    course_notes: str | None = Field(default=None, max_length=1000)

    @field_validator("race_date")
    @classmethod
    def future_race(cls, race_date: date) -> date:
        if race_date < date.today():
            raise ValueError("La date de course doit être aujourd’hui ou plus tard.")
        return race_date


class Onboarding(BaseModel):
    profile: RunnerProfile
    goal: RaceGoal


class CreatedRunner(BaseModel):
    id: UUID


@app.post("/runners", response_model=CreatedRunner, status_code=status.HTTP_201_CREATED)
def create_runner(onboarding: Onboarding) -> CreatedRunner:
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
                    Jsonb(onboarding.goal.model_dump(mode="json")),
                ),
            )
    except psycopg.OperationalError as error:
        raise HTTPException(
            status_code=503, detail="La base de données est indisponible."
        ) from error

    return CreatedRunner(id=runner_id)
