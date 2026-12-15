from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from induhub.core.errors import AppError

QUALITY = {
    "GOOD": 0,
    "BAD": 1,
    "UNCERTAIN": 2,
    "STALE": 3,
    "COMM_FAIL": 4,
    "CONFIG_ERROR": 5,
}


def normalize_quality(value: object) -> int:
    quality = QUALITY.get(str(value if value is not None else "GOOD").upper())
    if quality is None:
        raise AppError("INGEST_BAD_QUALITY", "quality 不合法", status_code=422)
    return quality


@dataclass(frozen=True)
class NormalizedReading:
    point_code: str
    value: float | str | bool
    quality: int
    device_ts: datetime


def _parse_ts(raw: str) -> datetime:
    try:
        value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AppError(
            "INGEST_BAD_TIMESTAMP", "时间格式不合法", status_code=422
        ) from exc
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    value = value.astimezone(UTC)
    if value > datetime.now(UTC) + timedelta(minutes=5):
        raise AppError(
            "INGEST_FUTURE_TIMESTAMP",
            "时间戳超过允许的未来范围",
            status_code=422,
        )
    return value


def normalize_payload(payload: dict) -> list[NormalizedReading]:
    if not isinstance(payload, dict):
        raise AppError("INGEST_BAD_PAYLOAD", "载荷必须是对象", status_code=422)
    if "ts" not in payload:
        raise AppError("INGEST_MISSING_TIMESTAMP", "缺少 ts", status_code=422)
    device_ts = _parse_ts(str(payload["ts"]))
    points = payload.get("points")
    if not isinstance(points, dict) or not points:
        raise AppError("INGEST_BAD_POINTS", "points 必须是非空对象", status_code=422)
    quality = normalize_quality(payload.get("quality", "GOOD"))
    readings: list[NormalizedReading] = []
    for code, value in points.items():
        if not isinstance(value, (int, float, str, bool)):
            raise AppError(
                "INGEST_BAD_VALUE", f"测点 {code} 的值类型不支持", status_code=422
            )
        readings.append(
            NormalizedReading(
                point_code=str(code),
                value=value,
                quality=quality,
                device_ts=device_ts,
            )
        )
    return readings
