"""Request bodies. Validation errors become 422 responses."""

from __future__ import annotations

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from .policy import ALL_FIELDS, ROLES
from .reports import validate_range

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD = 12


def _email(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 254 or not EMAIL_RE.match(value):
        raise ValueError("not a valid email address")
    return value


def _password(value: str) -> str:
    if len(value) < MIN_PASSWORD:
        raise ValueError(f"password must be at least {MIN_PASSWORD} characters")
    return value


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginIn(Strict):
    email: str
    password: str


class ForgotIn(Strict):
    email: str


class ResetIn(Strict):
    token: str
    new_password: str

    _check = field_validator("new_password")(_password)


class UserCreate(Strict):
    email: str
    password: str
    roles: list[str]
    tenant_id: str | None = None

    _check_email = field_validator("email")(_email)
    _check_password = field_validator("password")(_password)

    @field_validator("roles")
    @classmethod
    def _roles(cls, value: list[str]) -> list[str]:
        if not value:
            raise ValueError("at least one role is required")
        unknown = sorted(set(value) - ROLES)
        if unknown:
            raise ValueError(f"unknown roles: {', '.join(unknown)}")
        return sorted(set(value))


class ReportRequest(Strict):
    start: date
    end: date
    fields: list[str] | None = None
    tenant_id: str | None = None

    @field_validator("fields")
    @classmethod
    def _fields(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        if not value:
            raise ValueError("fields must not be empty")
        unknown = sorted(set(value) - set(ALL_FIELDS))
        if unknown:
            raise ValueError(f"unknown fields: {', '.join(unknown)}")
        return list(dict.fromkeys(value))

    @model_validator(mode="after")
    def _range(self) -> ReportRequest:
        validate_range(self.start, self.end)
        return self


class ExportRequest(ReportRequest):
    format: Literal["csv", "json"] = "csv"
