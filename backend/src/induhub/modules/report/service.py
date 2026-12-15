"""Scheduled CSV reports over tenant telemetry."""

from __future__ import annotations

import csv
import io
import smtplib
import ssl
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.core.config import settings
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.modules.device.models import Device
from induhub.modules.report.models import ReportDefinition, ReportRun
from induhub.modules.rules.crypto import decrypt_config
from induhub.modules.rules.delivery import (
    DeliveryError,
    send_webhook,
)
from induhub.modules.rules.models import NotificationChannel
from induhub.modules.telemetry import service as telemetry_service

PERIODS = {"daily", "weekly", "monthly"}
FORMATS = {"csv", "xlsx"}
COLUMNS = ("device_code", "point_code", "time", "value", "quality")
MAX_POINTS = 50
MAX_ROWS = 200000


def _bad(message: str) -> AppError:
    return AppError("VALID_REPORT", message, status_code=422)


def _definition(
    db: Session, principal: Principal, definition_id: int
) -> ReportDefinition:
    item = db.get(ReportDefinition, definition_id)
    if item is None or item.tenant_id != principal.tenant_id:
        raise AppError("NOT_FOUND_REPORT", "报表不存在", status_code=404)
    return item


def _validate(
    db: Session,
    tenant_id: int,
    name: str,
    device_ids: list[int],
    point_codes: list[str],
    period: str,
    hour: int,
    channel_ids: list[int],
    format: str = "csv",
    columns: list[str] | None = None,
) -> tuple[list[int], list[str], list[int], str, list[str]]:
    name = (name or "").strip()
    if not name:
        raise _bad("报表名称不能为空")
    devices = sorted({int(item) for item in device_ids})
    if not devices:
        raise _bad("至少选择一个设备")
    owned = set(
        db.scalars(
            select(Device.id).where(
                Device.tenant_id == tenant_id, Device.id.in_(devices)
            )
        ).all()
    )
    if owned != set(devices):
        raise _bad("设备不存在或不属于当前租户")
    points = sorted({str(item).strip() for item in point_codes if str(item).strip()})
    if not points:
        raise _bad("至少填写一个点位编码")
    if len(points) > MAX_POINTS:
        raise _bad(f"单个报表最多 {MAX_POINTS} 个点位")
    if period not in PERIODS:
        raise _bad("周期必须是 daily、weekly 或 monthly")
    if format not in FORMATS:
        raise _bad("报表格式必须是 csv 或 xlsx")
    selected = list(columns or COLUMNS)
    if not selected or any(item not in COLUMNS for item in selected):
        raise _bad("报表列不合法")
    selected = [item for item in COLUMNS if item in set(selected)]
    if hour < 0 or hour > 23:
        raise _bad("执行小时必须在 0 到 23 之间")
    channels = sorted({int(item) for item in channel_ids})
    if channels:
        found = set(
            db.scalars(
                select(NotificationChannel.id).where(
                    NotificationChannel.tenant_id == tenant_id,
                    NotificationChannel.id.in_(channels),
                    NotificationChannel.enabled.is_(True),
                )
            ).all()
        )
        if found != set(channels):
            raise _bad("通知通道不存在或已停用")
    return devices, points, channels, format, selected


def list_definitions(db: Session, principal: Principal) -> list[ReportDefinition]:
    return list(
        db.scalars(
            select(ReportDefinition)
            .where(ReportDefinition.tenant_id == principal.tenant_id)
            .order_by(ReportDefinition.id.desc())
        ).all()
    )


def create_definition(
    db: Session,
    principal: Principal,
    *,
    name: str,
    device_ids: list[int],
    point_codes: list[str],
    period: str,
    hour: int,
    channel_ids: list[int],
    enabled: bool = True,
    format: str = "csv",
    columns: list[str] | None = None,
) -> ReportDefinition:
    devices, points, channels, report_format, selected = _validate(
        db,
        principal.tenant_id,
        name,
        device_ids,
        point_codes,
        period,
        hour,
        channel_ids,
        format,
        columns,
    )
    item = ReportDefinition(
        tenant_id=principal.tenant_id,
        name=name.strip()[:128],
        device_ids=devices,
        point_codes=points,
        period=period,
        format=report_format,
        columns=selected,
        hour=hour,
        channel_ids=channels,
        enabled=enabled,
        created_by=principal.user_id,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def update_definition(
    db: Session,
    principal: Principal,
    definition_id: int,
    **changes,
) -> ReportDefinition:
    item = _definition(db, principal, definition_id)
    devices, points, channels, report_format, selected = _validate(
        db,
        principal.tenant_id,
        changes.get("name", item.name),
        changes.get("device_ids", item.device_ids),
        changes.get("point_codes", item.point_codes),
        changes.get("period", item.period),
        changes.get("hour", item.hour),
        changes.get("channel_ids", item.channel_ids),
        changes.get("format", item.format),
        changes.get("columns", item.columns),
    )
    item.name = str(changes.get("name", item.name)).strip()[:128]
    item.device_ids = devices
    item.point_codes = points
    item.period = str(changes.get("period", item.period))
    item.format = report_format
    item.columns = selected
    item.hour = int(changes.get("hour", item.hour))
    item.channel_ids = channels
    item.enabled = bool(changes.get("enabled", item.enabled))
    db.commit()
    db.refresh(item)
    return item


def delete_definition(db: Session, principal: Principal, definition_id: int) -> None:
    item = _definition(db, principal, definition_id)
    db.query(ReportRun).filter(ReportRun.definition_id == item.id).delete(
        synchronize_session=False
    )
    db.delete(item)
    db.commit()


def _period_end(period: str, hour: int, now: datetime) -> datetime:
    base = now.astimezone(UTC)
    if period == "daily":
        end = base.replace(hour=hour, minute=0, second=0, microsecond=0)
        if end > base:
            end -= timedelta(days=1)
        return end
    if period == "weekly":
        start_of_week = (base - timedelta(days=base.weekday())).replace(
            hour=hour, minute=0, second=0, microsecond=0
        )
        return start_of_week if start_of_week <= base else start_of_week - timedelta(days=7)
    first = base.replace(day=1, hour=hour, minute=0, second=0, microsecond=0)
    if first > base:
        first = (first - timedelta(days=1)).replace(day=1)
    return first


def _period_start(period: str, end: datetime) -> datetime:
    if period == "daily":
        return end - timedelta(days=1)
    if period == "weekly":
        return end - timedelta(days=7)
    return (end - timedelta(days=1)).replace(day=1)


def _render_report(
    rows: list[dict], columns: list[str], report_format: str
) -> bytes:
    if report_format == "xlsx":
        from openpyxl import Workbook

        workbook = Workbook(write_only=True)
        sheet = workbook.create_sheet("report")
        sheet.append(list(columns))
        for row in rows:
            cells = []
            for column in columns:
                value = row.get(column)
                if isinstance(value, datetime):
                    value = (
                        value.astimezone(UTC).replace(tzinfo=None)
                        if value.tzinfo
                        else value
                    )
                cells.append(value)
            sheet.append(cells)
        output = io.BytesIO()
        workbook.save(output)
        return output.getvalue()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([row.get(column) for column in columns])
    return buffer.getvalue().encode("utf-8")


def _generate_report(
    db: Session, definition: ReportDefinition, start: datetime, end: datetime
) -> tuple[bytes, int]:
    rows: list[dict] = []
    resolution = "raw" if db.get_bind().dialect.name == "sqlite" else "1h"
    for device_id in definition.device_ids:
        device = db.get(Device, device_id)
        if device is None or device.tenant_id != definition.tenant_id:
            continue
        for point_code in definition.point_codes:
            try:
                items, _ = telemetry_service.get_series(
                    db,
                    int(device_id),
                    definition.tenant_id,
                    str(point_code),
                    start,
                    end,
                    limit=10000,
                    resolution=resolution,
                    agg="avg",
                )
            except AppError:
                continue
            for item in items:
                if len(rows) >= MAX_ROWS:
                    raise _bad("报表行数超过上限")
                rows.append(
                    {
                        "device_code": device.code,
                        "point_code": point_code,
                        "time": item.get("time"),
                        "value": item.get("value"),
                        "quality": item.get("quality"),
                    }
                )
    columns = list(definition.columns or COLUMNS)
    data = _render_report(rows, columns, definition.format or "csv")
    return data, len(rows)


def _send_report_email(
    config: dict, subject: str, body: str, data: bytes, filename: str
) -> None:
    host = settings.smtp_host
    sender = settings.smtp_from
    if not host or not sender:
        raise DeliveryError("SMTP is not configured")
    recipients = config.get("to") or []
    if not recipients:
        raise DeliveryError("email recipients are missing")
    message = EmailMessage()
    message["From"] = sender
    message["To"] = ", ".join(recipients)
    message["Subject"] = subject
    message.set_content(body)
    if filename.endswith(".xlsx"):
        message.add_attachment(
            data,
            maintype="application",
            subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename=filename,
        )
    else:
        message.add_attachment(
            data, maintype="text", subtype="csv", filename=filename
        )
    try:
        with smtplib.SMTP(host, settings.smtp_port, timeout=10) as smtp:
            if settings.smtp_starttls:
                smtp.starttls(context=ssl.create_default_context())
            if settings.smtp_username:
                smtp.login(settings.smtp_username, settings.smtp_password or "")
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        raise DeliveryError("report email delivery failed") from exc


def _deliver(
    db: Session,
    definition: ReportDefinition,
    run: ReportRun,
    data: bytes,
    filename: str,
) -> tuple[bool, str | None]:
    channels = list(
        db.scalars(
            select(NotificationChannel).where(
                NotificationChannel.tenant_id == definition.tenant_id,
                NotificationChannel.id.in_(definition.channel_ids or []),
                NotificationChannel.enabled.is_(True),
            )
        ).all()
    )
    errors: list[str] = []
    for channel in channels:
        try:
            config = decrypt_config(channel.config_encrypted)
        except Exception:
            errors.append(f"{channel.name}: 配置无法解密")
            continue
        try:
            if channel.type == "webhook":
                send_webhook(
                    config,
                    {
                        "report": definition.name,
                        "period_start": run.period_start.isoformat(),
                        "period_end": run.period_end.isoformat(),
                        "rows": run.rows,
                        "filename": filename,
                        "csv": data.decode("utf-8"),
                    },
                )
            elif channel.type == "email":
                _send_report_email(
                    config,
                    f"InduHub report: {definition.name}",
                    f"Report {definition.name}\n"
                    f"Period: {run.period_start.isoformat()} - "
                    f"{run.period_end.isoformat()}\nRows: {run.rows}",
                    data,
                    filename,
                )
            else:
                errors.append(f"{channel.name}: 不支持的通道类型")
        except DeliveryError as exc:
            errors.append(f"{channel.name}: {exc}")
    return not errors, "; ".join(errors)[:512] or None


def generate(
    db: Session,
    definition: ReportDefinition,
    start: datetime,
    end: datetime,
) -> ReportRun:
    run = ReportRun(
        tenant_id=definition.tenant_id,
        definition_id=definition.id,
        status="running",
        period_start=start,
        period_end=end,
        created_at=datetime.now(UTC),
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    try:
        data, rows = _generate_report(db, definition, start, end)
        run.data = data
        run.rows = rows
        run.size = len(data)
        run.status = "completed"
        run.completed_at = datetime.now(UTC)
        extension = "xlsx" if (definition.format or "csv") == "xlsx" else "csv"
        filename = f"report-{definition.id}-{end.date().isoformat()}.{extension}"
        delivered, error = _deliver(db, definition, run, data, filename)
        run.delivered = delivered
        run.error = error
        definition.last_run_at = end
        db.commit()
    except Exception as exc:
        db.rollback()
        failed = db.get(ReportRun, run.id)
        if failed is None:
            raise
        failed.status = "failed"
        failed.error = str(exc)[:512]
        failed.completed_at = datetime.now(UTC)
        definition.last_run_at = end
        db.commit()
        db.refresh(failed)
        return failed
    db.refresh(run)
    return run


def run_due(db: Session, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    definitions = db.scalars(
        select(ReportDefinition).where(ReportDefinition.enabled.is_(True))
    ).all()
    generated = 0
    for definition in definitions:
        end = _period_end(definition.period, definition.hour, now)
        last = definition.last_run_at
        if last is not None:
            if last.tzinfo is None:
                last = last.replace(tzinfo=UTC)
            if last >= end:
                continue
        start = _period_start(definition.period, end)
        generate(db, definition, start, end)
        generated += 1
    return generated


def run_now(
    db: Session, principal: Principal, definition_id: int
) -> ReportRun:
    definition = _definition(db, principal, definition_id)
    now = datetime.now(UTC)
    end = _period_end(definition.period, definition.hour, now)
    start = _period_start(definition.period, end)
    return generate(db, definition, start, end)


def list_runs(
    db: Session, principal: Principal, definition_id: int, limit: int = 50
) -> list[ReportRun]:
    _definition(db, principal, definition_id)
    return list(
        db.scalars(
            select(ReportRun)
            .where(
                ReportRun.tenant_id == principal.tenant_id,
                ReportRun.definition_id == definition_id,
            )
            .order_by(ReportRun.id.desc())
            .limit(max(1, min(limit, 200)))
        ).all()
    )


def run_for_download(
    db: Session, principal: Principal, run_id: int
) -> ReportRun:
    run = db.get(ReportRun, run_id)
    if run is None or run.tenant_id != principal.tenant_id or run.data is None:
        raise AppError("NOT_FOUND_REPORT_RUN", "报表运行不存在", status_code=404)
    return run
