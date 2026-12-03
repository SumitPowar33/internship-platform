import re
from datetime import date

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

MIN_AGE = 13
ADULT_AGE = 18


def age_on(dob: date, today: date) -> int:
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


class RegisterIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    dob: date
    guardian_email: EmailStr | None = None
    guardian_consent: bool = False

    @field_validator("email", "guardian_email")
    @classmethod
    def _lower(cls, v):
        return v.lower() if v else v

    @field_validator("password")
    @classmethod
    def _strong(cls, v: str) -> str:
        if not (re.search(r"[A-Za-z]", v) and re.search(r"\d", v)):
            raise ValueError("Password needs at least one letter and one number")
        return v

    @model_validator(mode="after")
    def _age_rules(self):
        today = date.today()
        if self.dob > today:
            raise ValueError("Date of birth cannot be in the future")
        age = age_on(self.dob, today)
        if age < MIN_AGE:
            raise ValueError(f"You must be at least {MIN_AGE} to join")
        if age < ADULT_AGE:
            if not self.guardian_email or not self.guardian_consent:
                raise ValueError("Under 18: a parent or guardian email and their consent are required")
            if self.guardian_email == self.email:
                raise ValueError("Guardian email must be different from your own")
        else:
            # Minimal data: adults do not need guardian details, so we do not keep them.
            self.guardian_email = None
            self.guardian_consent = False
        return self


class LoginIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _lower(cls, v):
        return v.lower()


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: EmailStr
    role: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
