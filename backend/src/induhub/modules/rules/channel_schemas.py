"""Notification channel request and response models."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ChannelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=128)
    type: Literal["webhook", "email"]
    config: dict = Field(default_factory=dict)
    template: dict = Field(default_factory=dict)
    enabled: bool = True


class ChannelPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=128)
    enabled: bool | None = None
    config: dict | None = None
    template: dict | None = None


class ChannelOut(BaseModel):
    id: int
    name: str
    type: str
    enabled: bool
    template: dict
    created_at: datetime
    summary: dict


class ChannelListOut(BaseModel):
    items: list[ChannelOut]
    total: int
    page: int
    limit: int


class ChannelTestOut(BaseModel):
    sent: bool
    error: str | None = None
