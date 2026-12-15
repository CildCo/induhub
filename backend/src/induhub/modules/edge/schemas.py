"""Request and response models for edge nodes, tasks, logs and agent calls."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)
from pydantic_core import PydanticCustomError

NodeCode = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9_.-]+$",
    ),
]
NodeName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]
TaskAction = Literal["start", "stop", "restart", "upgrade"]
ReportStatus = Literal["running", "succeeded", "failed", "stopped"]


class EdgeNodeCreate(BaseModel):
    code: NodeCode
    name: NodeName
    site_id: int | None = None
    capabilities: dict = Field(default_factory=dict)


class EdgeNodeUpdate(BaseModel):
    name: NodeName | None = None
    site_id: int | None = None
    maintenance_mode: bool | None = None


class EdgeNodeOut(BaseModel):
    id: int
    site_id: int | None
    code: str
    name: str
    status: str
    version: str
    capabilities: dict
    desired_revision: int
    last_seen_at: datetime | None
    maintenance_mode: bool
    created_at: datetime
    updated_at: datetime
    instance_count: int = 0


class EdgeNodeCreatedOut(BaseModel):
    node: EdgeNodeOut
    token: str


class EdgeNodeListOut(BaseModel):
    items: list[EdgeNodeOut]
    total: int
    page: int
    limit: int


class EdgeTokenOut(BaseModel):
    token: str


class EdgeTaskIn(BaseModel):
    instance_id: int
    action: TaskAction


class EdgeTaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    node_id: int
    instance_id: int
    action: str
    status: str
    progress: int
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class EdgeTaskListOut(BaseModel):
    items: list[EdgeTaskOut]
    total: int
    page: int
    limit: int


class EdgeLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    instance_id: int
    time: datetime
    line: str


class EdgeLogListOut(BaseModel):
    items: list[EdgeLogOut]


class EdgeMetricOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    node_id: int
    time: datetime
    cpu: float | None
    memory: float | None
    storage: float | None
    temperature: float | None
    disk_free: int | None


class EdgeMetricListOut(BaseModel):
    items: list[EdgeMetricOut]


# --- agent ---------------------------------------------------------------


def _reject_non_numeric(value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PydanticCustomError(
            "edge_metric_numeric", "metrics must be numeric or null"
        )
    return value


class AgentHeartbeatIn(BaseModel):
    version: str = Field(default="", max_length=32)
    cpu: float | None = None
    memory: float | None = None
    storage: float | None = None
    temperature: float | None = None
    disk_free: int | None = None
    capabilities: dict = Field(default_factory=dict)

    @field_validator(
        "cpu", "memory", "storage", "temperature", "disk_free", mode="before"
    )
    @classmethod
    def _numeric(cls, value):
        return _reject_non_numeric(value)


class AgentHeartbeatOut(BaseModel):
    revision: int
    status: str


class DesiredInstanceOut(BaseModel):
    instance_id: int
    name: str
    driver_code: str
    driver_version: str
    image: str
    status: str
    config: dict
    env: dict[str, str]


class DesiredStateOut(BaseModel):
    revision: int
    instances: list[DesiredInstanceOut]


class AgentReportIn(BaseModel):
    task_id: int | None = None
    instance_id: int
    status: ReportStatus
    progress: int = Field(default=0, ge=0, le=100)
    error: str | None = Field(default=None, max_length=512)
    containers: list[str] | None = Field(default=None, max_length=100)


class AgentReportOut(BaseModel):
    task_id: int | None
    instance_status: str


class AgentLogsIn(BaseModel):
    instance_id: int
    lines: list[str] = Field(default_factory=list, max_length=100)


class AgentLogsOut(BaseModel):
    stored: int


class AgentTaskItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    instance_id: int
    action: str
    status: str
    created_at: datetime


class AgentTaskListOut(BaseModel):
    items: list[AgentTaskItemOut]
