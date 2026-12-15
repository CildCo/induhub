"""Request and response models for rules, executions and alarms."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class RuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    note: str | None
    enabled: bool
    trigger: dict
    condition: dict
    actions: list
    severity: str
    merge_window_minutes: int = 0
    merge_threshold: int = 5
    summary: str = ""
    created_at: datetime
    created_by: int | None
    updated_at: datetime


class RuleListOut(BaseModel):
    items: list[RuleOut]
    total: int
    page: int
    limit: int


class RuleExecutionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: int | None
    matched: bool
    error: str | None
    created_at: datetime
    summary: dict


class RuleExecutionListOut(BaseModel):
    items: list[RuleExecutionOut]
    total: int
    page: int
    limit: int


class RuleExecutionDetailOut(RuleExecutionOut):
    id: int
    rule_id: int


class RuleTestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    context: dict = Field(default_factory=dict)


class RuleSimulateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: dict
    context: dict = Field(default_factory=dict)
    device_id: int | None = None


class RuleTestConditionOut(BaseModel):
    field: str
    op: str
    matched: bool
    expected: object | None = None
    actual: object | None = None


class RuleTestActionOut(BaseModel):
    type: str
    summary: str


class RuleTestOut(BaseModel):
    matched: bool
    conditions: list[RuleTestConditionOut]
    message: str
    trigger_matched: bool = True
    note: str | None = None
    actions: list[RuleTestActionOut] = Field(default_factory=list)
    would_create_alarm: bool = False
    side_effects: bool = False
    summary: str = ""
    affected_devices: list[dict] = Field(default_factory=list)


class AlarmOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rule_id: int
    device_id: int
    asset_id: int | None = None
    asset_name: str | None = None
    rule_name: str | None = None
    device_code: str | None = None
    device_name: str | None = None
    severity: str
    status: str
    message: str
    labels: dict
    first_triggered_at: datetime
    last_triggered_at: datetime
    count: int
    acknowledged_by: int | None
    acknowledged_at: datetime | None
    silenced_until: datetime | None
    resolved_at: datetime | None
    assigned_to: int | None = None
    assigned_by: int | None = None
    assigned_at: datetime | None = None
    assignee_name: str | None = None
    sla_due_at: datetime | None = None
    age_seconds: int = 0
    overdue: bool = False
    created_at: datetime


class AlarmAssignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: int | None = None


class AlarmNoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=500)


class AlarmBulkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ids: list[int] = Field(min_length=1, max_length=200)
    user_id: int | None = None


class AlarmBulkSkipOut(BaseModel):
    id: int
    code: str
    message: str


class AlarmBulkOut(BaseModel):
    updated: int
    skipped: list[AlarmBulkSkipOut]


class AlarmAssigneeGroupOut(BaseModel):
    assigned_to: int | None
    assignee_name: str | None = None
    total: int
    critical: int
    overdue: int
    oldest_at: datetime | None = None


class AlarmSummaryOut(BaseModel):
    active: int
    acknowledged: int
    silenced: int
    critical: int
    overdue: int
    unassigned: int
    mine: int
    oldest_active_at: datetime | None = None
    by_assignee: list[AlarmAssigneeGroupOut] = Field(default_factory=list)


class AlarmEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: str
    actor_id: int | None
    message: str | None
    created_at: datetime


class AlarmDetailOut(AlarmOut):
    events: list[AlarmEventOut]


class AlarmEventListOut(BaseModel):
    items: list[AlarmEventOut]
    total: int
    page: int
    limit: int


class AlarmListOut(BaseModel):
    items: list[AlarmOut]
    total: int
    page: int
    limit: int


class AlarmDeliveryOut(BaseModel):
    id: int
    channel_id: int
    channel_name: str
    status: str
    attempts: int
    last_error: str | None
    next_attempt_at: datetime
    sent_at: datetime | None
    created_at: datetime


class AlarmDeliveryListOut(BaseModel):
    items: list[AlarmDeliveryOut]


class AlarmSilenceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    until: datetime
