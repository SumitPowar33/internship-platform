from datetime import date, datetime
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator


class EnrollIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    program_id: int


class PaymentOut(BaseModel):
    provider: str
    amount_inr: int
    status: str
    message: str


class EnrollmentOut(BaseModel):
    id: int
    status: str
    track_slug: str
    track_title: str
    months: int
    price_inr: int
    total_weeks: int
    start_date: date | None
    current_week: int
    mentor_name: str | None


class EnrollResultOut(BaseModel):
    enrollment: EnrollmentOut
    payment: PaymentOut


class SubmissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: int
    url: str
    notes: str
    status: str
    score: int | None
    feedback: str | None
    created_at: datetime
    reviewed_at: datetime | None


class TaskOut(BaseModel):
    id: int
    week_no: int
    title: str
    unlocked: bool
    brief: str | None  # hidden until the week unlocks
    deliverables: str | None
    resources: str | None
    latest_submission: SubmissionOut | None
    tailored_reason: str | None = None  # set when a mentor swapped this week for the student


class SubmitIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    url: str = Field(max_length=500)
    notes: str = Field(default="", max_length=2000)

    @field_validator("url")
    @classmethod
    def _https_link(cls, v: str) -> str:
        parts = urlsplit(v)
        if parts.scheme != "https" or not parts.hostname or "." not in parts.hostname:
            raise ValueError("Use a full https:// link, for example your GitHub repository")
        if parts.username or parts.password:
            raise ValueError("Links must not contain a username or password")
        if any(c.isspace() for c in v):
            raise ValueError("Links cannot contain spaces")
        return v
