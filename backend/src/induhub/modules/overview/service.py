from sqlalchemy import func
from sqlalchemy.orm import Session

from induhub.core.scope import ScopeContext, apply_device_scope
from induhub.modules.device.models import Device
from induhub.modules.telemetry.models import Reading


def overview(db: Session, scope: ScopeContext) -> dict:
    total = apply_device_scope(db.query(Device), scope).count()
    online = apply_device_scope(
        db.query(Device).filter(Device.connectivity_status == "online"), scope
    ).count()

    reading_query = (
        db.query(func.count())
        .select_from(Reading)
        .join(Device, Device.id == Reading.device_id)
    )
    if scope.tenant_id is not None:
        reading_query = reading_query.filter(Reading.tenant_id == scope.tenant_id)
    readings = apply_device_scope(reading_query, scope).scalar() or 0

    recent = (
        apply_device_scope(db.query(Device), scope)
        .order_by(Device.created_at.desc())
        .limit(5)
        .all()
    )

    return {
        "devices_total": total,
        "devices_online": online,
        "devices_offline": total - online,
        "readings_total": readings,
        "recent_devices": [
            {
                "id": d.id,
                "code": d.code,
                "name": d.name,
                "connectivity_status": d.connectivity_status,
            }
            for d in recent
        ],
    }
