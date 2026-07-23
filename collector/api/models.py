# -*- coding: utf-8 -*-
"""API request models with strict validation."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, conlist, constr

class RegisterIn(BaseModel):
    email: EmailStr
    password: constr(min_length=8)
    locale: Literal['en', 'zh-CN'] = 'en'

class LoginIn(BaseModel):
    email: EmailStr
    password: str
    locale: Literal['en', 'zh-CN'] = 'en'

class SendCodeIn(BaseModel):
    email: EmailStr
    purpose: Literal["verify", "reset"]
    locale: Literal['en', 'zh-CN'] = 'en'

class VerifyCodeIn(BaseModel):
    email: EmailStr
    code: constr(pattern=r"^\d{6}$")

class ResetIn(BaseModel):
    email: EmailStr
    code: constr(pattern=r"^\d{6}$")
    password: constr(min_length=8)

class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: constr(min_length=8)

class LocaleIn(BaseModel):
    locale: Literal['en', 'zh-CN']


class ConfirmStudyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: constr(min_length=16, max_length=128)
    execution_mode: Literal["fixture", "integration", "production"] = "production"
    required_persona_ids: conlist(
        constr(strip_whitespace=True, min_length=8, max_length=128),
        max_length=200,
    ) = Field(default_factory=list)


class PreflightIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: constr(strip_whitespace=True, min_length=3, max_length=4000)
    output_locale: Literal["en", "zh-CN"]


class SourceDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["accept_rednote", "decline", "unclear"]


_PersonaName = constr(strip_whitespace=True, min_length=1, max_length=100)
_PersonaDescription = constr(strip_whitespace=True, min_length=1, max_length=2000)
_PersonaFact = constr(strip_whitespace=True, min_length=1, max_length=500)
_PersonaTrait = constr(strip_whitespace=True, min_length=1, max_length=64)
_PersonaTag = constr(strip_whitespace=True, min_length=1, max_length=64)
_PersonaId = constr(strip_whitespace=True, min_length=8, max_length=128)


class PersonaMembershipIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tags: conlist(_PersonaTag, max_length=20) = Field(default_factory=list)
    note: constr(max_length=1000) = ""
    group: constr(max_length=128) = ""


class CustomPersonaDraftIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: _PersonaName
    description: _PersonaDescription
    provided_facts: conlist(_PersonaFact, max_length=50) = Field(default_factory=list)


class CustomPersonaConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    draft_id: _PersonaId


class CustomPersonaProfilePatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: _PersonaName | None = None
    description: _PersonaDescription | None = None
    facts: conlist(_PersonaFact, max_length=50) | None = None
    traits: conlist(_PersonaTrait, max_length=30) | None = None


class CustomPersonaPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version_id: _PersonaId
    profile: CustomPersonaProfilePatchIn
