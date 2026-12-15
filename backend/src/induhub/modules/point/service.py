from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.csv_import import read_csv_rows
from induhub.core.errors import AppError
from induhub.modules.point.models import Point
from induhub.modules.point.schemas import PointImportIn

POINT_IMPORT_MAX_ROWS = 500
_CODE_MAX = 64
_NAME_MAX = 128
_DATA_TYPE_MAX = 16
_UNIT_MAX = 32


def validate_point(range_min: float | None, range_max: float | None) -> None:
    if range_min is not None and range_max is not None and range_min >= range_max:
        raise AppError(
            "VALID_POINT_RANGE",
            "测点量程上下限必须递增",
            status_code=422,
            details={"range_min": range_min, "range_max": range_max},
        )


def _failed(row: int, code: str, error: str) -> dict:
    return {"row": row, "code": code, "status": "failed", "error": error}


def import_points(db: Session, device, payload: PointImportIn) -> dict:
    """Bulk-create points on one device from a mapped CSV.

    Every row is independent: duplicates and validation errors are reported
    per row, and each creation runs in its own SAVEPOINT so an integrity race
    cannot discard the rows that already succeeded.
    """
    mapping = payload.mapping
    rows = read_csv_rows(
        payload.csv,
        {
            "code": mapping.code,
            "name": mapping.name,
            "data_type": mapping.data_type,
            "unit": mapping.unit,
        },
        max_rows=POINT_IMPORT_MAX_ROWS,
    )
    existing_codes = set(
        db.scalars(
            select(Point.code).where(
                Point.tenant_id == device.tenant_id,
                Point.device_id == device.id,
            )
        ).all()
    )

    results: list[dict] = []
    pending: list[tuple[int, str, str, str, str | None]] = []
    seen: set[str] = set()
    for index, row in enumerate(rows, start=1):
        raw_code = row["code"].strip()
        if not 0 < len(raw_code) <= _CODE_MAX:
            results.append(_failed(index, raw_code, "测点编码不合法"))
            continue
        code = raw_code
        if code in seen or code in existing_codes:
            results.append(_failed(index, code, "测点编码已存在"))
            continue
        seen.add(code)
        name = row["name"].strip()
        if not 0 < len(name) <= _NAME_MAX:
            results.append(_failed(index, code, "名称不能为空"))
            continue
        data_type = (row.get("data_type") or "").strip() or "number"
        if len(data_type) > _DATA_TYPE_MAX:
            results.append(_failed(index, code, "数据类型不合法"))
            continue
        unit = (row.get("unit") or "").strip() or None
        if unit is not None and len(unit) > _UNIT_MAX:
            results.append(_failed(index, code, "单位过长"))
            continue
        pending.append((index, code, name, data_type, unit))
        results.append({})

    created = failed = 0
    for row, code, name, data_type, unit in pending:
        point = Point(
            tenant_id=device.tenant_id,
            device_id=device.id,
            code=code,
            name=name,
            data_type=data_type,
            unit=unit,
        )
        try:
            with db.begin_nested():
                db.add(point)
                db.flush()
        except IntegrityError:
            results[row - 1] = _failed(row, code, "测点编码已存在")
        else:
            results[row - 1] = {
                "row": row,
                "code": code,
                "status": "created",
                "device_id": device.id,
            }
    db.commit()

    for result in results:
        if result["status"] == "created":
            created += 1
        else:
            failed += 1
    return {
        "items": results,
        "created": created,
        "skipped": 0,
        "failed": failed,
    }
