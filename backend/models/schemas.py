"""Pydantic v2 schemas for KlipShort AI API."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator, model_validator


class CaptionLanguage(str, Enum):
    hinglish = "hinglish"
    hindi    = "hindi"
    english  = "english"


class JobStatusEnum(str, Enum):
    queued     = "queued"
    processing = "processing"
    completed  = "completed"
    failed     = "failed"
    expired    = "expired"


class UploadResponse(BaseModel):
    job_id:             str
    status:             JobStatusEnum
    credits_remaining:  int
    estimated_duration: int = Field(description="Estimated seconds to process")


class ClipResult(BaseModel):
    index: int = Field(ge=1)
    title: str
    hook_score: float = Field(default=0, ge=0, le=100)
    duration: float
    download_url: Optional[str] = None
    captions_preview: str = ""


class JobStatusResponse(BaseModel):
    job_id:          str
    status:          JobStatusEnum
    progress:        int = Field(ge=0, le=100)
    step:            Optional[str]      = None
    output_url:      Optional[str]      = None
    output_url_expires_at: Optional[datetime] = None
    thumbnail_url:   Optional[str]      = None
    expires_at:      Optional[datetime] = None
    duration:        Optional[float]    = None
    clips: list[ClipResult] = Field(default_factory=list)
    current_clip: int = 0
    clip_count: int = 0
    filename:        str
    caption_language: CaptionLanguage
    created_at:      datetime
    error_message:   Optional[str]      = None
    stage_index:     int = Field(default=0, ge=0, le=9)
    retry_count:     int = Field(default=0, ge=0)
    retry_at:        Optional[datetime] = None
    refund_pending: bool = False


class CreditBalance(BaseModel):
    credits:  int
    is_paid:  bool
    plan:     str
    unlimited: bool = False
    role: str = "user"


class CodeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=3, max_length=64)

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value):
        import re
        if not isinstance(value, str):
            raise ValueError("Code must be a string")
        value = value.strip().upper()
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{2,63}", value):
            raise ValueError("Use 3–64 letters, numbers, hyphens or underscores")
        return value


class CreatePromoCode(CodeInput):
    credits: StrictInt = Field(default=0, ge=0, le=1_000_000)
    unlimited: StrictBool = False
    active: StrictBool = True

    @model_validator(mode="after")
    def validate_grant(self):
        if not self.active:
            raise ValueError("New codes must be active")
        if self.unlimited and self.credits:
            raise ValueError("Choose credits or unlimited access")
        if not self.unlimited and self.credits <= 0:
            raise ValueError("A credit code must grant at least one credit")
        return self


class UpdateUserAccess(BaseModel):
    model_config = ConfigDict(extra="forbid")
    credits: StrictInt | None = Field(default=None, ge=1, le=1_000_000)
    unlimited: StrictBool | None = None

    @model_validator(mode="after")
    def require_change(self):
        if self.credits is None and self.unlimited is None:
            raise ValueError("Provide credits to add or an unlimited access setting")
        return self


class PromoCodeRecord(BaseModel):
    code: str
    credits: int
    unlimited: bool
    active: bool
    redemption_count: int = 0
    created_at: datetime | None = None
    revoked_at: datetime | None = None
    created_by: str | None = None


class AdminUserRecord(CreditBalance):
    uid: str
    email: str | None = None
    display_name: str | None = None
    created_at: datetime | None = None


class CleanupResponse(BaseModel):
    deleted_count:   int
    freed_storage_mb: float
    errors:          list[str] = []


class HealthResponse(BaseModel):
    status:            str
    version:           str
    redis_connected:   bool
    firebase_connected: bool
