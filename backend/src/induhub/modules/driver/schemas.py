from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Checksum = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]
DriverName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]
PackageUri = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)
]


class DriverIn(BaseModel):
    manifest: dict
    package_uri: PackageUri | None = None
    checksum: Checksum


class DriverOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    version: str
    protocol: str
    manifest: dict
    package_uri: str | None
    checksum: str
    status: str
    created_at: datetime


class ChannelIn(BaseModel):
    name: DriverName
    protocol: str
    config: dict = {}


class ChannelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    protocol: str
    config: dict
    created_at: datetime
    instance_count: int = 0


class InstanceIn(BaseModel):
    driver_id: int
    site_id: int | None = None
    name: DriverName
    device_code: str | None = None
    channel_id: int | None = None
    runtime: Literal["node-red", "python"] = "node-red"
    config: dict = {}


class InstanceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    driver_id: int
    site_id: int | None
    edge_node_id: int | None
    channel_id: int | None
    name: str
    config: dict
    runtime: str
    status: str
    device_code: str | None
    collector_token_prefix: str | None = None
    collector_token: str | None = None
    node_package_ids: list[int] = []
    resources: dict = {}
    write_locked: bool = False
    requires_deploy_approval: bool = False
    log_retention_rows: int | None = None
    log_retention_days: int | None = None
    tag_count: int = 0
    deploy_revision: int
    deployed_at: datetime | None
    last_test_ok: bool | None
    last_test_error: str | None
    last_test_at: datetime | None
    created_at: datetime


class NodePackageAssignIn(BaseModel):
    package_ids: list[int] = []


class InstanceResourcesIn(BaseModel):
    cpu_request: str = "100m"
    cpu_limit: str = "500m"
    memory_request: str = "128Mi"
    memory_limit: str = "512Mi"


class HealthOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    driver_instance_id: int
    status: str
    last_error: str | None
    metrics: dict
    updated_at: datetime


TagName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]
TagAddress = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]
PointCode = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
]


class TagIn(BaseModel):
    name: TagName
    comment: str | None = None
    address: TagAddress
    data_type: str = "real"
    cycle_ms: int = 1000
    acquisition_mode: str = "cyclic"
    access: str = "read"
    point_code: str | None = None
    scale: float = 1.0
    offset: float = 0.0
    byte_order: Literal["big", "little"] = "big"
    word_order: Literal["big", "little"] = "big"
    bit: int | None = None
    deadband: float | None = None
    timestamp_source: Literal["collector", "source"] = "collector"
    write_min: float | None = None
    write_max: float | None = None
    write_values: list | None = None
    write_confirm: bool = False
    requires_approval: bool = False
    enabled: bool = True


class TagUpdate(BaseModel):
    name: TagName | None = None
    comment: str | None = None
    address: TagAddress | None = None
    data_type: str | None = None
    cycle_ms: int | None = None
    acquisition_mode: str | None = None
    access: str | None = None
    point_code: str | None = None
    scale: float | None = None
    offset: float | None = None
    byte_order: Literal["big", "little"] | None = None
    word_order: Literal["big", "little"] | None = None
    bit: int | None = None
    deadband: float | None = None
    timestamp_source: Literal["collector", "source"] | None = None
    write_min: float | None = None
    write_max: float | None = None
    write_values: list | None = None
    write_confirm: bool | None = None
    requires_approval: bool | None = None
    enabled: bool | None = None


class TagOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    driver_instance_id: int
    name: str
    comment: str | None
    address: str
    data_type: str
    cycle_ms: int
    acquisition_mode: str
    access: str
    point_code: str
    scale: float
    offset: float
    byte_order: str
    word_order: str
    bit: int | None
    deadband: float | None
    timestamp_source: str
    write_min: float | None
    write_max: float | None
    write_values: list | None
    write_confirm: bool
    requires_approval: bool
    enabled: bool
    created_at: datetime


class InterlockIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_device_code: str | None = Field(default=None, max_length=64)
    source_point_code: str = Field(min_length=1, max_length=64)
    operator: Literal["gt", "gte", "lt", "lte", "eq", "ne"] = "gt"
    threshold: float
    action: Literal["block", "approval"] = "block"
    message: str = Field(default="", max_length=256)
    enabled: bool = True


class InterlockUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_device_code: str | None = Field(default=None, max_length=64)
    source_point_code: str | None = Field(default=None, min_length=1, max_length=64)
    operator: Literal["gt", "gte", "lt", "lte", "eq", "ne"] | None = None
    threshold: float | None = None
    action: Literal["block", "approval"] | None = None
    message: str | None = Field(default=None, max_length=256)
    enabled: bool | None = None


class CommandInterlockIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service: str = Field(default="*", max_length=64)
    source_point_code: str = Field(min_length=1, max_length=64)
    operator: Literal["gt", "gte", "lt", "lte", "eq", "ne"] = "gt"
    threshold: float
    action: Literal["block", "approval"] = "block"
    message: str = Field(default="", max_length=256)
    enabled: bool = True


class CommandInterlockOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device_id: int
    service: str
    source_point_code: str
    operator: str
    threshold: float
    action: str
    message: str
    enabled: bool
    created_at: datetime


class InterlockOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tag_id: int
    source_device_code: str | None
    source_point_code: str
    operator: str
    threshold: float
    action: str
    message: str
    enabled: bool
    created_at: datetime


class TagBulkIn(BaseModel):
    ids: list[int] = []
    cycle_ms: int | None = None
    acquisition_mode: str | None = None
    access: str | None = None
    enabled: bool | None = None


class DeployOut(BaseModel):
    id: int
    deploy_revision: int
    status: str
    device_code: str | None
    device_created: bool
    points_created: int
    tags: int


class TestCheckOut(BaseModel):
    key: str
    label: str
    status: str
    message: str


class TestOut(BaseModel):
    ok: bool
    message: str
    tested_at: datetime
    checks: list[TestCheckOut] = []


class DiscoverIn(BaseModel):
    start: int = 0
    count: int = 16
    area: str = "HR"
    unit_id: int | None = None
    node_id: str | None = None
    depth: int = 2
    db_number: int | None = None


class DiscoverPointOut(BaseModel):
    address: int
    value: bool | int | float | str | None = None
    label: str
    node_id: str | None = None
    node_class: str | None = None


class DiscoverOut(BaseModel):
    protocol: str
    supported: bool
    points: list[DiscoverPointOut] = []
    error: str | None = None


class TagBulkDeleteIn(BaseModel):
    ids: list[int] = []


class TraceToggleIn(BaseModel):
    enabled: bool


class TraceEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    direction: str
    kind: str
    payload: dict
    created_at: datetime


class TraceOut(BaseModel):
    enabled: bool
    retention_minutes: int
    items: list[TraceEventOut]


class DeployPreviewIssue(BaseModel):
    tag_id: int
    tag_name: str
    message: str


class DeployPreviewOut(BaseModel):
    ok: bool
    errors: list[DeployPreviewIssue] = []
    warnings: list[str] = []
    enabled_tags: int
    disabled_tags: int
    points_created: int
    points_reused: int
    device_code: str | None
    device_created: bool
    duplicate_addresses: list[str] = []


class DiagnosticsOut(BaseModel):
    instance: dict
    tags: int
    enabled_tags: int
    device_code: str | None
    health: HealthOut | None
    last_test_ok: bool | None
    last_test_error: str | None
    last_test_at: datetime | None


class CollectorIn(BaseModel):
    code: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
    ]
    name: DriverName


class CollectorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    status: str
    last_seen_at: datetime | None
    created_at: datetime


class CollectorSecretOut(BaseModel):
    collector: CollectorOut
    secret: str


class CollectorConfigOut(BaseModel):
    collector: dict
    devices: list[dict]


class CollectorReadingIn(BaseModel):
    device_code: str
    readings: list[dict]


class TagImportIn(BaseModel):
    csv: str | None = None
    mapping: dict[str, str | None] = {}
    rows: list[dict] = []


class LogRetentionIn(BaseModel):
    rows: int
    days: int


class RuntimeIn(BaseModel):
    runtime: Literal["node-red", "python"]


class CustomFlowIn(BaseModel):
    flow: list[dict]


class WriteIn(BaseModel):
    tag_id: int | None = None
    point_code: str | None = None
    value: Any
    confirm: bool = False
    approval_id: int | None = None


class WriteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    write_id: str
    driver_instance_id: int
    tag_id: int
    point_code: str
    address: str
    data_type: str
    value: Any
    status: str
    confirm: bool
    requested_by: int | None
    approval_id: int | None
    requested_at: datetime
    expires_at: datetime
    readback: Any | None
    error: str | None
    completed_at: datetime | None


class DeployHistoryOut(BaseModel):
    id: int
    revision: int
    deployed_by: int | None
    deployed_at: datetime
    rolled_back_from: int | None
    tag_count: int
    config_keys: list[str]
