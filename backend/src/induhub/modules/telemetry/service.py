import csv
import io
import math
import re
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_, select, text, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core import metrics
from induhub.core.config import settings
from induhub.core.errors import AppError
from induhub.ingest.normalize import NormalizedReading
from induhub.modules.device.models import Device
from induhub.modules.point.models import Point
from induhub.modules.quota import service as quota_service
from induhub.modules.telemetry.models import Reading, ReadingLatest
from induhub.modules.tenant.models import Tenant


def _value_columns(value: float | str | bool) -> tuple[float | None, str | None]:
    numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
    return (float(value), None) if numeric else (None, str(value))


AUTO_POINT_BUDGET = 1000

RESOLUTIONS = frozenset({"auto", "raw", "1m", "1h", "1d"})
AGGREGATES = frozenset({"avg", "min", "max", "count"})

# CSV export: fixed batch size keeps memory bounded; the hard row cap silently
# ends the stream (documented in the runbook) rather than emitting a marker row.
EXPORT_BATCH_SIZE = 1000
EXPORT_MAX_ROWS = 200000
CSV_HEADER = ("time", "device_code", "point_code", "value", "quality")

# Live stream: one page per poll and a short rewind on first connect so rows
# committed just before the client subscribes are not lost.
STREAM_LIMIT = 500
STREAM_INITIAL_LOOKBACK = timedelta(seconds=5)

StreamCursor = tuple[datetime, int, int, datetime]

# Fixed identifiers only: user input is never interpolated into SQL.
_RESOLUTION_VIEWS = {"1m": "reading_1m", "1h": "reading_1h", "1d": "reading_1d"}
_AGGREGATE_COLUMNS = {"avg": "avg", "min": "min", "max": "max", "count": "count"}
_NUMERIC_DATA_TYPES = frozenset(
    {"number", "int", "integer", "float", "double", "decimal"}
)


def _aware(value: datetime) -> datetime:
    return (
        value.replace(tzinfo=UTC)
        if value.tzinfo is None
        else value.astimezone(UTC)
    )


def write_readings(
    db: Session,
    device: Device,
    readings: list[NormalizedReading],
    *,
    mark_online: bool = True,
    evaluate_rules: bool = True,
) -> int:
    tenant = db.get(Tenant, device.tenant_id)
    if tenant is None or tenant.status != "active":
        raise AppError("TENANT_DISABLED", "租户已停用", status_code=403)
    if device.lifecycle_status != "active":
        raise AppError("DEVICE_INACTIVE", "设备未激活或已停用", status_code=403)
    codes = {reading.point_code for reading in readings}
    points = {
        point.code: point
        for point in db.scalars(
            select(Point).where(Point.device_id == device.id, Point.code.in_(codes))
        ).all()
    }
    missing = codes - points.keys()
    if missing:
        raise AppError(
            "INGEST_UNKNOWN_POINT",
            "存在未登记的测点",
            status_code=422,
            details={"missing": sorted(missing)},
        )

    received = datetime.now(UTC)
    if quota_service.readings_limit(db, device.tenant_id) is not None:
        # Only tenants with a daily limit need serialization; unlimited
        # tenants use the atomic usage upsert instead of a per-batch lock.
        quota_service.lock_tenant(db, device.tenant_id)
        quota_service.ensure_readings_limit(
            db, device.tenant_id, len(readings)
        )
    inserted: list[NormalizedReading] = []
    for reading in readings:
        point = points[reading.point_code]
        value_double, value_text = _value_columns(reading.value)
        exists = db.get(Reading, (device.id, point.id, reading.device_ts))
        if exists is None:
            db.flush()
            try:
                with db.begin_nested():
                    db.add(
                        Reading(
                            tenant_id=device.tenant_id,
                            device_id=device.id,
                            point_id=point.id,
                            time=reading.device_ts,
                            value_double=value_double,
                            value_text=value_text,
                            quality=reading.quality,
                            received_ts=received,
                        )
                    )
                    db.flush()
                inserted.append(reading)
            except IntegrityError:
                pass
        latest = db.get(ReadingLatest, (device.id, point.id))
        if latest is None:
            db.add(
                ReadingLatest(
                    tenant_id=device.tenant_id,
                    device_id=device.id,
                    point_id=point.id,
                    value_double=value_double,
                    value_text=value_text,
                    quality=reading.quality,
                    device_ts=reading.device_ts,
                    received_ts=received,
                )
            )
        elif _aware(reading.device_ts) >= _aware(latest.device_ts):
            latest.value_double = value_double
            latest.value_text = value_text
            latest.quality = reading.quality
            latest.device_ts = reading.device_ts
            latest.received_ts = received
    if mark_online:
        device.last_seen_at = received
        device.connectivity_status = "online"
    if inserted:
        quota_service.record_readings(db, device.tenant_id, len(inserted))
    db.commit()
    metrics.add_readings(len(inserted))
    if inserted and evaluate_rules:
        try:
            from induhub.modules.rules.hooks import on_telemetry

            on_telemetry(db, device, inserted)
        except Exception:
            # Rule evaluation is isolated from ingest: never surface its failure.
            db.rollback()
    return len(readings)


def _dialect_name(db: Session) -> str:
    return db.get_bind().dialect.name


def _query_dt(db: Session, value: datetime) -> datetime:
    if _dialect_name(db) == "sqlite":
        return value.replace(tzinfo=None)
    return value


def get_latest(db: Session, device_id: int, tenant_id: int) -> list[dict]:
    now = datetime.now(UTC)
    rows = db.execute(
        select(ReadingLatest, Point.code, Point.name, Point.unit)
        .join(Point, Point.id == ReadingLatest.point_id)
        .where(
            ReadingLatest.device_id == device_id,
            ReadingLatest.tenant_id == tenant_id,
        )
    ).all()
    items: list[dict] = []
    for latest, code, name, unit in rows:
        device_ts = latest.device_ts
        if device_ts is not None and device_ts.tzinfo is None:
            device_ts = device_ts.replace(tzinfo=UTC)
        age = (now - device_ts).total_seconds() if device_ts is not None else None
        items.append(
            {
                "point_code": code,
                "point_name": name,
                "unit": unit,
                "value": latest.value_double
                if latest.value_double is not None
                else latest.value_text,
                "quality": latest.quality,
                "device_ts": latest.device_ts,
                "received_ts": latest.received_ts,
                "age_seconds": round(age, 1) if age is not None else None,
                "stale": age is not None
                and age > settings.telemetry_stale_seconds,
            }
        )
    return items


def choose_resolution(
    start: datetime, end: datetime, limit: int = 2000
) -> str:
    """Pick raw or a continuous-aggregate resolution for an auto query.

    The point budget is fixed at AUTO_POINT_BUDGET; ``limit`` is accepted for
    the stable service interface but does not widen the auto target.
    """
    span_seconds = (end - start).total_seconds()
    bucket = max(1, math.ceil(span_seconds / AUTO_POINT_BUDGET))
    if bucket <= 1:
        return "raw"
    if bucket <= 60:
        return "1m"
    if bucket <= 3600:
        return "1h"
    return "1d"


def _point_or_error(
    db: Session, device_id: int, tenant_id: int, point_code: str
) -> Point:
    point = db.scalar(
        select(Point).where(
            Point.device_id == device_id,
            Point.tenant_id == tenant_id,
            Point.code == point_code,
        )
    )
    if point is None:
        raise AppError("NOT_FOUND_POINT", "测点不存在", status_code=404)
    return point


def _raw_series(
    db: Session,
    point: Point,
    device_id: int,
    tenant_id: int,
    start: datetime,
    end: datetime,
    limit: int,
) -> list[dict]:
    rows = db.scalars(
        select(Reading)
        .where(
            Reading.device_id == device_id,
            Reading.tenant_id == tenant_id,
            Reading.point_id == point.id,
            Reading.time >= _query_dt(db, start),
            Reading.time <= _query_dt(db, end),
        )
        .order_by(Reading.time.asc())
        .limit(limit)
    ).all()
    return [
        {
            "time": row.time,
            "value": row.value_double
            if row.value_double is not None
            else row.value_text,
            "quality": row.quality,
        }
        for row in rows
    ]


def _aggregate_series(
    db: Session,
    point: Point,
    device_id: int,
    tenant_id: int,
    start: datetime,
    end: datetime,
    limit: int,
    resolution: str,
    agg: str,
) -> list[dict]:
    view = _RESOLUTION_VIEWS[resolution]
    column = _AGGREGATE_COLUMNS[agg]
    # ``view`` and ``column`` come from fixed dicts after whitelist validation;
    # all caller values are bound parameters.
    statement = text(
        f"""
        SELECT bucket, {column} AS value
        FROM {view}
        WHERE tenant_id = :tenant_id
          AND device_id = :device_id
          AND point_id = :point_id
          AND bucket >= :start
          AND bucket <= :end
        ORDER BY bucket ASC
        LIMIT :limit
        """
    )
    rows = db.execute(
        statement,
        {
            "tenant_id": tenant_id,
            "device_id": device_id,
            "point_id": point.id,
            "start": _query_dt(db, start),
            "end": _query_dt(db, end),
            "limit": limit,
        },
    ).all()
    return [
        {"time": row.bucket, "value": row.value, "quality": None}
        for row in rows
    ]


def get_series(
    db: Session,
    device_id: int,
    tenant_id: int,
    point_code: str,
    start: datetime,
    end: datetime,
    limit: int = 2000,
    resolution: str = "auto",
    agg: str = "avg",
) -> tuple[list[dict], str]:
    if resolution not in RESOLUTIONS:
        raise AppError("RESOLUTION_INVALID", "分辨率不合法", status_code=422)
    if agg not in AGGREGATES:
        raise AppError("AGG_INVALID", "聚合方式不合法", status_code=422)

    point = _point_or_error(db, device_id, tenant_id, point_code)

    if resolution == "auto":
        chosen = (
            "raw"
            if _dialect_name(db) == "sqlite"
            else choose_resolution(start, end, limit)
        )
    else:
        chosen = resolution

    if chosen == "raw":
        return _raw_series(db, point, device_id, tenant_id, start, end, limit), "raw"

    data_type = (point.data_type or "number").lower()
    if data_type not in _NUMERIC_DATA_TYPES:
        raise AppError(
            "AGG_TEXT_UNSUPPORTED", "文本测点不支持聚合", status_code=422
        )
    if _dialect_name(db) == "sqlite":
        raise AppError(
            "AGG_UNAVAILABLE", "当前数据库不支持聚合查询", status_code=503
        )

    return (
        _aggregate_series(
            db,
            point,
            device_id,
            tenant_id,
            start,
            end,
            limit,
            chosen,
            agg,
        ),
        chosen,
    )


def read_new_readings(
    db: Session,
    tenant_id: int,
    device_ids: Sequence[int] | None,
    cursor: StreamCursor | None,
    limit: int = STREAM_LIMIT,
) -> tuple[list[dict], StreamCursor | None, bool]:
    """Read one page of newly received readings for the live stream.

    ``cursor`` is the ``(received_ts, device_id, point_id, time)`` tuple of the
    last emitted row. A row-value ``tuple_()`` comparison is used so readings
    that share ``received_ts`` are paginated without duplicates or gaps. When
    ``cursor`` is None the first poll starts five seconds in the past.

    ``device_ids=None`` means every device in the tenant; an explicit empty
    sequence means no devices. The caller is responsible for resolving device
    scope, so the tenant predicate here is the isolation boundary.
    """
    if limit < 1:
        raise ValueError("limit must be positive")

    if device_ids is not None:
        device_ids = list(dict.fromkeys(device_ids))
        if not device_ids:
            return [], cursor, False

    statement = (
        select(
            Reading.received_ts,
            Reading.device_id,
            Reading.point_id,
            Reading.time,
            Reading.value_double,
            Reading.value_text,
            Reading.quality,
            Point.code,
        )
        .join(Point, Point.id == Reading.point_id)
        .where(Reading.tenant_id == tenant_id)
    )
    if device_ids is not None:
        statement = statement.where(Reading.device_id.in_(device_ids))
    if cursor is None:
        since = datetime.now(UTC) - STREAM_INITIAL_LOOKBACK
        statement = statement.where(Reading.received_ts > since)
    else:
        statement = statement.where(
            tuple_(
                Reading.received_ts,
                Reading.device_id,
                Reading.point_id,
                Reading.time,
            )
            > tuple_(*cursor)
        )

    # Fetch one extra row to tell the caller whether another page is waiting.
    rows = db.execute(
        statement.order_by(
            Reading.received_ts.asc(),
            Reading.device_id.asc(),
            Reading.point_id.asc(),
            Reading.time.asc(),
        ).limit(limit + 1)
    ).all()
    has_more = len(rows) > limit
    page = rows[:limit]

    items = [
        {
            "device_id": row.device_id,
            "point_code": row.code,
            "value": row.value_double
            if row.value_double is not None
            else row.value_text,
            "quality": row.quality,
            "device_ts": row.time,
            "received_ts": row.received_ts,
        }
        for row in page
    ]
    next_cursor: StreamCursor | None = cursor
    if page:
        last = page[-1]
        next_cursor = (
            last.received_ts,
            last.device_id,
            last.point_id,
            last.time,
        )
    return items, next_cursor, has_more


_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@")

def _csv_safe(value: object) -> object:
    """Prefix text that a spreadsheet would evaluate as a formula."""
    if isinstance(value, str) and value.startswith(_CSV_FORMULA_PREFIXES):
        return "'" + value
    return value


def export_filename(device_code: str) -> str:
    """Return a header-safe ``telemetry-<device_code>-<ts>.csv`` filename."""
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", device_code)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    return f"telemetry-{safe or 'device'}-{stamp}.csv"


def _export_point_ids(
    db: Session, device_id: int, tenant_id: int, point_codes: str | None
) -> list[int] | None:
    if not point_codes:
        return None
    codes = list(
        dict.fromkeys(code.strip() for code in point_codes.split(",") if code.strip())
    )
    if not codes:
        return None
    rows = db.execute(
        select(Point.id, Point.code).where(
            Point.device_id == device_id,
            Point.tenant_id == tenant_id,
            Point.code.in_(codes),
        )
    ).all()
    found = {code for _, code in rows}
    missing = [code for code in codes if code not in found]
    if missing:
        raise AppError(
            "NOT_FOUND_POINT",
            "测点不存在",
            status_code=404,
            details={"missing": missing},
        )
    return [point_id for point_id, _ in rows]


def _csv_batches(
    db: Session,
    device: Device,
    start: datetime,
    end: datetime,
    point_ids: list[int] | None,
    batch_size: int,
    max_rows: int,
) -> Iterator[str]:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_HEADER)
    yield buffer.getvalue()
    buffer.seek(0)
    buffer.truncate(0)

    emitted = 0
    cursor_time: datetime | None = None
    cursor_point_id: int | None = None
    while emitted < max_rows:
        limit = min(batch_size, max_rows - emitted)
        statement = (
            select(
                Reading.time,
                Reading.point_id,
                Reading.value_double,
                Reading.value_text,
                Reading.quality,
                Point.code,
            )
            .join(Point, Point.id == Reading.point_id)
            .where(
                Reading.device_id == device.id,
                Reading.tenant_id == device.tenant_id,
                Point.device_id == device.id,
                Point.tenant_id == device.tenant_id,
                Reading.time >= _query_dt(db, start),
                Reading.time <= _query_dt(db, end),
            )
            .order_by(Reading.time.asc(), Reading.point_id.asc())
            .limit(limit)
        )
        if point_ids is not None:
            statement = statement.where(Reading.point_id.in_(point_ids))
        if cursor_time is not None:
            # Keyset cursor on the (time, point_id) primary-key suffix keeps
            # batches stable without OFFSET and without buffering all rows.
            statement = statement.where(
                or_(
                    Reading.time > _query_dt(db, cursor_time),
                    and_(
                        Reading.time == _query_dt(db, cursor_time),
                        Reading.point_id > cursor_point_id,
                    ),
                )
            )
        rows = db.execute(statement).all()
        if not rows:
            break
        for row in rows:
            value = (
                row.value_double
                if row.value_double is not None
                else (row.value_text or "")
            )
            writer.writerow(
                [
                    _aware(row.time).isoformat(),
                    device.code,
                    row.code,
                    _csv_safe(value),
                    row.quality,
                ]
            )
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate(0)
        emitted += len(rows)
        cursor_time = rows[-1].time
        cursor_point_id = rows[-1].point_id
        if len(rows) < limit:
            break


def iter_export_csv(
    db: Session,
    device: Device,
    start: datetime,
    end: datetime,
    point_codes: str | None = None,
    resolution: str = "raw",
    batch_size: int = EXPORT_BATCH_SIZE,
    max_rows: int = EXPORT_MAX_ROWS,
) -> Iterator[str]:
    """Return a streaming CSV iterator for a device's raw readings.

    Validation runs eagerly so the router can still answer with a JSON error
    before the response starts. Only ``raw`` is supported: aggregated export
    would require merging per-point bucket streams, which this task keeps out
    of scope; other values raise 422 ``EXPORT_RESOLUTION_UNSUPPORTED``.
    """
    if resolution != "raw":
        raise AppError(
            "EXPORT_RESOLUTION_UNSUPPORTED",
            "导出仅支持 raw 分辨率",
            status_code=422,
        )
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    if max_rows < 0:
        raise ValueError("max_rows must be non-negative")
    point_ids = _export_point_ids(db, device.id, device.tenant_id, point_codes)
    return _csv_batches(
        db, device, start, end, point_ids, batch_size, max_rows
    )
