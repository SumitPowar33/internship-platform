from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ProgramOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    months: int
    price_inr: int
    total_weeks: int


class TrackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    slug: str
    title: str
    summary: str
    programs: list[ProgramOut]


class WeekOut(BaseModel):
    week_no: int
    title: str


class TrackDetailOut(TrackOut):
    curriculum: list[WeekOut]  # titles of the 6-month program's weeks (public preview)


class QuestionOut(BaseModel):
    """A test question as students see it: never includes the correct answer."""

    id: int
    text: str
    options: list[str]


class TestStartOut(BaseModel):
    __test__ = False

    attempt_id: int
    track_slug: str
    time_limit_minutes: int
    expires_at: datetime
    questions: list[QuestionOut]


class TestSubmitIn(BaseModel):
    __test__ = False
    model_config = ConfigDict(extra="forbid")

    answers: list[int | None] = Field(max_length=50)


class TestResultOut(BaseModel):
    __test__ = False

    attempt_id: int
    track_slug: str
    score: int
    total: int
    percent: int
    level: str
    message: str


class AttemptSummaryOut(BaseModel):
    attempt_id: int
    track_slug: str
    score: int | None
    total: int
    level: str | None
    started_at: datetime
    submitted_at: datetime | None
