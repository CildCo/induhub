import json
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from induhub.core.config import settings
from induhub.core.errors import AppError
from induhub.core.security import create_access_token
from induhub.ingest.mqtt import handle_mqtt_message
from induhub.modules.command.models import DeviceCommand
from induhub.modules.command.schemas import CommandIn, CommandOut, CommandReply
from induhub.modules.command.service import (
    _current_model,
    cancel_command,
    create_command,
    get_command,
    handle_reply,
    validate_command,
)
from induhub.modules.device.models import (
    Device,
    DeviceCredential,
    hashed_secret,
    new_secret,
)
from induhub.modules.iam.models import Role, UserRole
from induhub.modules.outbox.models import MqttOutbox
from induhub.modules.product.models import Product, ThingModelVersion
from induhub.modules.tenant.models import Tenant

MODEL = {
    "properties": [],
    "services": [
        {
            "key": "set_mode",
            "name": "设置模式",
            "input": [
                {
                    "key": "mode",
                    "name": "模式",
                    "type": "enum",
                    "values": ["auto", "manual"],
                },
                {"key": "level", "name": "级别", "type": "integer"},
                {"key": "enabled", "name": "启用", "type": "boolean"},
                {"key": "label", "name": "标签", "type": "string"},
                {"key": "detail", "name": "详情", "type": "object"},
                {"key": "ratio", "name": "比例", "type": "number"},
            ],
            "output": [],
        },
        {
            "key": "reboot",
            "name": "重启",
            "input": [
                {
                    "key": "delay",
                    "name": "延迟",
                    "type": "integer",
                    "required": True,
                }
            ],
            "output": [],
        },
        {"key": "noop", "name": "空操作", "input": [], "output": []},
    ],
}

OTHER_MODEL = {
    "properties": [],
    "services": [{"key": "special", "name": "特殊", "input": [], "output": []}],
}

VALID_PARAMS = {
    "mode": "auto",
    "level": 3,
    "enabled": True,
    "label": "L-1",
    "detail": {"room": "A-1", "samples": [1, 2.5]},
    "ratio": 0.75,
}


def _utc(value):
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _seed_device(
    db,
    *,
    tenant_code="default",
    device_code="DEV-1",
    model=MODEL,
    with_model=True,
    lifecycle_status="active",
    device_version=False,
    with_credential=True,
    credential_expires_at=None,
    credential_revoked=False,
):
    tenant = db.scalar(select(Tenant).where(Tenant.code == tenant_code))
    if tenant is None:
        tenant = Tenant(code=tenant_code, name=tenant_code)
        db.add(tenant)
        db.flush()
    product = Product(tenant_id=tenant.id, code=f"P-{device_code}", name="P")
    db.add(product)
    db.flush()
    version = None
    if with_model:
        version = ThingModelVersion(
            tenant_id=tenant.id,
            product_id=product.id,
            version=1,
            model=model,
            status="published",
        )
        db.add(version)
        db.flush()
        product.current_model_version_id = version.id
    device = Device(
        tenant_id=tenant.id,
        product_id=product.id,
        code=device_code,
        name=device_code,
        lifecycle_status=lifecycle_status,
        model_version_id=version.id if (version is not None and device_version) else None,
    )
    db.add(device)
    db.flush()
    if with_credential:
        db.add(
            DeviceCredential(
                tenant_id=tenant.id,
                device_id=device.id,
                secret_hash=hashed_secret(new_secret()),
                expires_at=credential_expires_at,
                revoked=credential_revoked,
            )
        )
    db.commit()
    return device


def _commands(db):
    return list(db.scalars(select(DeviceCommand).order_by(DeviceCommand.id)))


def _outbox(db):
    return list(db.scalars(select(MqttOutbox).order_by(MqttOutbox.id)))


# --- validate_command ---


def test_validate_command_rejects_unknown_service(db):
    device = _seed_device(db)

    with pytest.raises(AppError) as exc:
        validate_command(db, device, "missing", {})

    assert exc.value.code == "VALID_COMMAND_UNKNOWN_SERVICE"
    assert exc.value.status_code == 422


def test_validate_command_returns_normalized_params(db):
    device = _seed_device(db)

    assert validate_command(db, device, "set_mode", VALID_PARAMS) == VALID_PARAMS


def test_validate_command_allows_empty_params_for_paramless_service(db):
    device = _seed_device(db)

    assert validate_command(db, device, "noop", {}) == {}


def test_validate_command_rejects_non_dict_params(db):
    device = _seed_device(db)

    with pytest.raises(AppError) as exc:
        validate_command(db, device, "set_mode", ["bad"])

    assert exc.value.code == "VALID_COMMAND_PARAMS"
    assert exc.value.status_code == 422


def test_validate_command_rejects_unknown_param(db):
    device = _seed_device(db)

    with pytest.raises(AppError) as exc:
        validate_command(db, device, "set_mode", {"nope": 1})

    assert exc.value.code == "VALID_COMMAND_PARAMS"
    assert exc.value.details.get("field") == "nope"


def test_validate_command_requires_required_param(db):
    device = _seed_device(db)

    with pytest.raises(AppError) as exc:
        validate_command(db, device, "reboot", {})

    assert exc.value.code == "VALID_COMMAND_PARAMS"
    assert exc.value.details.get("field") == "delay"
    assert exc.value.details.get("required") is True


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"mode": "bad"}, "mode"),
        ({"level": 1.5}, "level"),
        ({"level": True}, "level"),
        ({"enabled": 1}, "enabled"),
        ({"label": 5}, "label"),
        ({"detail": []}, "detail"),
        ({"ratio": "fast"}, "ratio"),
    ],
)
def test_validate_command_checks_param_types(db, params, field):
    device = _seed_device(db)

    with pytest.raises(AppError) as exc:
        validate_command(db, device, "set_mode", params)

    assert exc.value.code == "VALID_COMMAND_PARAMS"
    assert exc.value.details.get("field") == field


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_validate_command_rejects_nested_non_finite(db, bad):
    device = _seed_device(db)

    with pytest.raises(AppError) as exc:
        validate_command(db, device, "set_mode", {"detail": {"samples": [1.0, bad]}})

    assert exc.value.code == "VALID_COMMAND_PARAMS"
    assert exc.value.status_code == 422
    assert exc.value.details.get("field") == "params"


def test_validate_command_returns_deep_copy(db):
    device = _seed_device(db)
    detail = {"samples": [1, 2]}
    params = {"detail": detail}

    normalized = validate_command(db, device, "set_mode", params)

    assert normalized == params
    assert normalized is not params
    assert normalized["detail"] is not detail
    normalized["detail"]["samples"].append(3)
    assert params == {"detail": {"samples": [1, 2]}}


def test_validate_command_without_model_is_rejected(db):
    device = _seed_device(db, with_model=False)

    with pytest.raises(AppError) as exc:
        validate_command(db, device, "noop", {})

    assert exc.value.code == "VALID_COMMAND_NO_MODEL"
    assert exc.value.status_code == 422


def test_validate_command_rejects_unpublished_current_model(db):
    device = _seed_device(db)
    product = db.get(Product, device.product_id)
    version = db.get(ThingModelVersion, product.current_model_version_id)
    version.status = "draft"
    db.commit()

    with pytest.raises(AppError) as exc:
        validate_command(db, device, "noop", {})

    assert exc.value.code == "VALID_COMMAND_NO_MODEL"
    assert exc.value.status_code == 422


def test_validate_command_uses_device_pinned_version(db):
    device = _seed_device(db, with_model=False, device_version=True)
    product = db.get(Product, device.product_id)
    product.current_model_version_id = None
    version = ThingModelVersion(
        tenant_id=device.tenant_id,
        product_id=device.product_id,
        version=1,
        model=MODEL,
        status="published",
    )
    db.add(version)
    db.flush()
    device.model_version_id = version.id
    db.commit()

    assert _current_model(db, device) == MODEL
    assert validate_command(db, device, "set_mode", VALID_PARAMS) == VALID_PARAMS


def test_validate_command_ignores_other_tenants_version(db):
    other = _seed_device(db, tenant_code="other", device_code="DEV-OTHER")
    device = _seed_device(db, with_model=False)
    version_id = db.scalar(
        select(ThingModelVersion.id).where(
            ThingModelVersion.tenant_id == other.tenant_id
        )
    )
    device.model_version_id = version_id
    db.commit()

    with pytest.raises(AppError) as exc:
        validate_command(db, device, "noop", {})

    assert exc.value.code == "VALID_COMMAND_NO_MODEL"


def test_current_model_rejects_other_product_version(db):
    device = _seed_device(db)
    other_product = Product(tenant_id=device.tenant_id, code="P-OTHER", name="Other")
    db.add(other_product)
    db.flush()
    other_version = ThingModelVersion(
        tenant_id=device.tenant_id,
        product_id=other_product.id,
        version=1,
        model=OTHER_MODEL,
        status="published",
    )
    db.add(other_version)
    db.flush()
    device.model_version_id = other_version.id
    db.commit()

    with pytest.raises(AppError) as exc:
        _current_model(db, device)

    assert exc.value.code == "VALID_COMMAND_NO_MODEL"


# --- create_command ---


def test_create_command_persists_pending_row(db):
    device = _seed_device(db)
    before = datetime.now(UTC)

    command = create_command(
        db, device, "set_mode", VALID_PARAMS, requested_by=42
    )

    after = datetime.now(UTC)
    assert command.id > 0
    assert command.command_id.startswith("cmd_")
    assert len(command.command_id) == len("cmd_") + 32
    assert command.tenant_id == device.tenant_id
    assert command.device_id == device.id
    assert command.service == "set_mode"
    assert command.params == VALID_PARAMS
    assert command.status == "pending"
    assert command.requested_by == 42
    assert command.response is None
    assert command.responded_at is None
    assert command.retries == 0
    assert command.error is None
    expected = before + timedelta(seconds=settings.command_timeout_seconds)
    assert abs((_utc(command.expires_at) - expected).total_seconds()) < 5
    assert after <= _utc(command.expires_at)

    assert _commands(db) == [command]


def test_create_command_enqueues_outbox_with_reference(db):
    device = _seed_device(db)

    command = create_command(db, device, "set_mode", VALID_PARAMS, requested_by=None)

    rows = _outbox(db)
    assert len(rows) == 1
    row = rows[0]
    assert row.tenant_id == device.tenant_id
    assert row.topic == f"iot/v1/{device.code}/command"
    assert row.qos == 1
    assert row.retain is False
    assert row.payload == {
        "command_id": command.command_id,
        "service": "set_mode",
        "params": VALID_PARAMS,
        "expires_at": _utc(command.expires_at).isoformat(),
    }
    assert row.reference_type == "command"
    assert row.reference_id == command.id


def test_create_command_uses_qualified_topic_for_named_tenant(db):
    device = _seed_device(db, tenant_code="acme", device_code="DEV-ACME")

    create_command(db, device, "noop", {}, requested_by=None)

    assert _outbox(db)[0].topic == "iot/v1/acme/DEV-ACME/command"


def test_create_command_honors_explicit_future_expiry(db):
    device = _seed_device(db)
    expires_at = datetime.now(UTC) + timedelta(minutes=5)

    command = create_command(
        db, device, "noop", {}, requested_by=None, expires_at=expires_at
    )

    assert _utc(command.expires_at) == expires_at


def test_create_command_rejects_naive_expiry(db):
    device = _seed_device(db)
    naive = datetime.now() + timedelta(minutes=5)

    with pytest.raises(AppError) as exc:
        create_command(db, device, "noop", {}, requested_by=None, expires_at=naive)

    assert exc.value.code == "VALID_COMMAND_EXPIRY"
    assert exc.value.status_code == 422
    assert _commands(db) == []
    assert _outbox(db) == []


def test_create_command_rejects_non_datetime_expiry(db):
    device = _seed_device(db)

    with pytest.raises(AppError) as exc:
        create_command(
            db,
            device,
            "noop",
            {},
            requested_by=None,
            expires_at="2026-12-01T00:00:00Z",
        )

    assert exc.value.code == "VALID_COMMAND_EXPIRY"
    assert exc.value.status_code == 422
    assert _commands(db) == []
    assert _outbox(db) == []


def test_create_command_does_not_alias_caller_params(db):
    device = _seed_device(db)
    detail = {"samples": [1]}
    params = {"detail": detail}

    command = create_command(db, device, "set_mode", params, requested_by=None)

    detail["samples"].append(2)
    assert command.params == {"detail": {"samples": [1]}}
    assert _outbox(db)[0].payload["params"] == {"detail": {"samples": [1]}}


def test_create_command_rejects_past_expiry(db):
    device = _seed_device(db)
    past = datetime.now(UTC) - timedelta(seconds=1)

    with pytest.raises(AppError) as exc:
        create_command(db, device, "noop", {}, requested_by=None, expires_at=past)

    assert exc.value.code == "VALID_COMMAND_EXPIRY"
    assert _commands(db) == []
    assert _outbox(db) == []


def test_create_command_rejects_inactive_device(db):
    device = _seed_device(db, lifecycle_status="disabled")

    with pytest.raises(AppError) as exc:
        create_command(db, device, "noop", {}, requested_by=None)

    assert exc.value.code == "CONFLICT_DEVICE_STATE"
    assert exc.value.status_code == 409
    assert _commands(db) == []
    assert _outbox(db) == []


@pytest.mark.parametrize(
    "credential_kwargs",
    [
        {"with_credential": False},
        {"credential_expires_at": datetime(2020, 1, 1, tzinfo=UTC)},
        {"credential_revoked": True},
    ],
)
def test_create_command_requires_active_credential(db, credential_kwargs):
    device = _seed_device(db, **credential_kwargs)

    with pytest.raises(AppError) as exc:
        create_command(db, device, "noop", {}, requested_by=None)

    assert exc.value.code == "CONFLICT_DEVICE_CREDENTIAL"
    assert exc.value.status_code == 409
    assert _commands(db) == []
    assert _outbox(db) == []


# --- idempotency ---


def test_create_command_same_idempotency_key_returns_existing(db):
    device = _seed_device(db)

    first = create_command(
        db, device, "noop", {}, requested_by=42, idempotency_key="key-1"
    )
    second = create_command(
        db, device, "set_mode", VALID_PARAMS, requested_by=42, idempotency_key="key-1"
    )

    assert second.id == first.id
    assert second.command_id == first.command_id
    assert len(_commands(db)) == 1
    assert len(_outbox(db)) == 1


def test_create_command_different_idempotency_key_creates_new(db):
    device = _seed_device(db)

    first = create_command(
        db, device, "noop", {}, requested_by=42, idempotency_key="key-1"
    )
    second = create_command(
        db, device, "noop", {}, requested_by=42, idempotency_key="key-2"
    )

    assert second.id != first.id
    assert len(_commands(db)) == 2
    assert len(_outbox(db)) == 2


def test_create_command_omitted_idempotency_key_creates_separate_commands(db):
    device = _seed_device(db)

    first = create_command(db, device, "noop", {}, requested_by=42)
    second = create_command(db, device, "noop", {}, requested_by=42)

    assert second.id != first.id
    assert len(_commands(db)) == 2
    assert len(_outbox(db)) == 2


def test_create_command_scopes_idempotency_to_requester(db):
    device = _seed_device(db)

    first = create_command(
        db, device, "noop", {}, requested_by=1, idempotency_key="key-1"
    )
    second = create_command(
        db, device, "noop", {}, requested_by=2, idempotency_key="key-1"
    )

    assert second.id != first.id
    assert len(_commands(db)) == 2


def test_create_command_concurrent_idempotency_conflict_returns_existing(
    db, monkeypatch
):
    device = _seed_device(db)
    existing = create_command(
        db, device, "noop", {}, requested_by=42, idempotency_key="race"
    )

    import induhub.modules.command.service as command_service

    real_lookup = command_service._existing_idempotent_command
    calls = {"count": 0}

    def miss_first_lookup(*args, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            return None
        return real_lookup(*args, **kwargs)

    monkeypatch.setattr(
        command_service, "_existing_idempotent_command", miss_first_lookup
    )

    replayed = create_command(
        db, device, "noop", {}, requested_by=42, idempotency_key="race"
    )

    assert calls["count"] == 2
    assert replayed.id == existing.id
    assert len(_commands(db)) == 1
    assert len(_outbox(db)) == 1


def test_create_command_rejects_invalid_service_without_writes(db):
    device = _seed_device(db)

    with pytest.raises(AppError) as exc:
        create_command(db, device, "missing", {}, requested_by=None)

    assert exc.value.code == "VALID_COMMAND_UNKNOWN_SERVICE"
    assert _commands(db) == []
    assert _outbox(db) == []


def test_create_command_rejects_invalid_params_without_writes(db):
    device = _seed_device(db)

    with pytest.raises(AppError) as exc:
        create_command(db, device, "set_mode", {"mode": "bad"}, requested_by=None)

    assert exc.value.code == "VALID_COMMAND_PARAMS"
    assert _commands(db) == []
    assert _outbox(db) == []


# --- get_command ---


def test_get_command_by_pk_and_command_id(db):
    device = _seed_device(db)
    command = create_command(db, device, "noop", {}, requested_by=None)

    assert get_command(db, device.tenant_id, command.id).id == command.id
    assert (
        get_command(db, device.tenant_id, command.command_id).id == command.id
    )


def test_get_command_absent_is_404(db):
    device = _seed_device(db)

    with pytest.raises(AppError) as exc:
        get_command(db, device.tenant_id, 9999)

    assert exc.value.code == "NOT_FOUND_COMMAND"
    assert exc.value.status_code == 404


def test_get_command_cross_tenant_is_403(db):
    device = _seed_device(db)
    other = _seed_device(db, tenant_code="other", device_code="DEV-OTHER")
    command = create_command(db, device, "noop", {}, requested_by=None)

    with pytest.raises(AppError) as exc:
        get_command(db, other.tenant_id, command.id)

    assert exc.value.status_code == 403
    assert exc.value.code == "PERM_DENIED"


# --- cancel_command ---


@pytest.mark.parametrize("status", ["pending", "sent"])
def test_cancel_command_transitions_active_states(db, status):
    device = _seed_device(db)
    command = create_command(db, device, "noop", {}, requested_by=None)
    command.status = status
    db.commit()

    cancelled = cancel_command(db, device.tenant_id, command.id)

    assert cancelled.status == "cancelled"
    assert cancelled.responded_at is not None
    assert _utc(cancelled.responded_at) <= datetime.now(UTC)


@pytest.mark.parametrize("status", ["success", "failed", "cancelled", "timeout"])
def test_cancel_command_rejects_terminal_states(db, status):
    device = _seed_device(db)
    command = create_command(db, device, "noop", {}, requested_by=None)
    command.status = status
    db.commit()

    with pytest.raises(AppError) as exc:
        cancel_command(db, device.tenant_id, command.id)

    assert exc.value.code == "CONFLICT_COMMAND_STATE"
    assert exc.value.status_code == 409


def test_cancel_command_absent_is_404(db):
    device = _seed_device(db)

    with pytest.raises(AppError) as exc:
        cancel_command(db, device.tenant_id, 9999)

    assert exc.value.status_code == 404


def test_cancel_command_cross_tenant_is_403(db):
    device = _seed_device(db)
    other = _seed_device(db, tenant_code="other", device_code="DEV-OTHER")
    command = create_command(db, device, "noop", {}, requested_by=None)

    with pytest.raises(AppError) as exc:
        cancel_command(db, other.tenant_id, command.id)

    assert exc.value.status_code == 403


# --- handle_reply ---


@pytest.mark.parametrize("status", ["success", "failed"])
def test_handle_reply_records_result(db, status):
    device = _seed_device(db)
    command = create_command(db, device, "noop", {}, requested_by=None)

    accepted = handle_reply(
        db,
        device,
        {
            "command_id": command.command_id,
            "status": status,
            "result": {"ok": status == "success"},
        },
    )

    assert accepted == 1
    db.refresh(command)
    assert command.status == status
    assert command.response == {"ok": status == "success"}
    assert command.responded_at is not None


def test_handle_reply_accepts_sent_command(db):
    device = _seed_device(db)
    command = create_command(db, device, "noop", {}, requested_by=None)
    command.status = "sent"
    db.commit()

    assert (
        handle_reply(
            db,
            device,
            {"command_id": command.command_id, "status": "success", "result": {}},
        )
        == 1
    )
    db.refresh(command)
    assert command.status == "success"


def test_handle_reply_duplicate_is_ignored(db):
    device = _seed_device(db)
    command = create_command(db, device, "noop", {}, requested_by=None)
    payload = {
        "command_id": command.command_id,
        "status": "success",
        "result": {"first": True},
    }

    assert handle_reply(db, device, payload) == 1
    assert (
        handle_reply(
            db,
            device,
            {"command_id": command.command_id, "status": "failed", "result": {}},
        )
        == 0
    )

    db.refresh(command)
    assert command.status == "success"
    assert command.response == {"first": True}


def test_handle_reply_unknown_command_is_ignored(db):
    device = _seed_device(db)

    assert (
        handle_reply(
            db,
            device,
            {"command_id": "cmd_missing", "status": "success", "result": {}},
        )
        == 0
    )


def test_handle_reply_wrong_device_is_ignored(db):
    device = _seed_device(db)
    other = _seed_device(db, device_code="DEV-2")
    command = create_command(db, device, "noop", {}, requested_by=None)

    assert (
        handle_reply(
            db,
            other,
            {"command_id": command.command_id, "status": "success", "result": {}},
        )
        == 0
    )
    db.refresh(command)
    assert command.status == "pending"


def test_handle_reply_after_expiry_but_before_worker_succeeds(db):
    device = _seed_device(db)
    command = create_command(db, device, "noop", {}, requested_by=None)
    command.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()

    assert (
        handle_reply(
            db,
            device,
            {
                "command_id": command.command_id,
                "status": "success",
                "result": {"ok": True},
            },
        )
        == 1
    )
    db.refresh(command)
    assert command.status == "success"
    assert command.response == {"ok": True}

    # The worker only picks up active commands, so a later sweep cannot retry
    # this already-terminal command.
    now = datetime.now(UTC)
    retryable = [
        row
        for row in _commands(db)
        if row.status in {"pending", "sent"} and _utc(row.expires_at) <= now
    ]
    assert retryable == []


def test_handle_reply_after_cancel_does_not_change_terminal_state(db):
    device = _seed_device(db)
    command = create_command(db, device, "noop", {}, requested_by=None)
    cancel_command(db, device.tenant_id, command.id)

    assert (
        handle_reply(
            db,
            device,
            {"command_id": command.command_id, "status": "failed", "result": {}},
        )
        == 0
    )
    db.refresh(command)
    assert command.status == "cancelled"
    assert command.response is None


def test_cancel_after_reply_does_not_change_terminal_state(db):
    device = _seed_device(db)
    command = create_command(db, device, "noop", {}, requested_by=None)
    assert (
        handle_reply(
            db,
            device,
            {"command_id": command.command_id, "status": "success", "result": {}},
        )
        == 1
    )

    with pytest.raises(AppError) as exc:
        cancel_command(db, device.tenant_id, command.id)

    assert exc.value.code == "CONFLICT_COMMAND_STATE"
    assert exc.value.status_code == 409
    db.refresh(command)
    assert command.status == "success"


def test_handle_reply_rejects_non_finite_result(db):
    device = _seed_device(db)
    command = create_command(db, device, "noop", {}, requested_by=None)

    with pytest.raises(AppError) as exc:
        handle_reply(
            db,
            device,
            {
                "command_id": command.command_id,
                "status": "success",
                "result": {"samples": [1.0, float("nan")]},
            },
        )

    assert exc.value.code == "VALID_COMMAND_REPLY"
    assert exc.value.status_code == 422
    db.refresh(command)
    assert command.status == "pending"
    assert command.response is None


@pytest.mark.parametrize(
    "payload",
    [
        {"command_id": "", "status": "success", "result": {}},
        {"command_id": "cmd_x", "status": "maybe", "result": {}},
        {"command_id": "cmd_x", "status": ["success"], "result": {}},
        {"command_id": "cmd_x", "status": {"value": "success"}, "result": {}},
        {"command_id": "cmd_x", "status": "success", "result": []},
        "not-a-dict",
    ],
)
def test_handle_reply_rejects_malformed_payload(db, payload):
    device = _seed_device(db)

    with pytest.raises(AppError) as exc:
        handle_reply(db, device, payload)

    assert exc.value.code == "VALID_COMMAND_REPLY"
    assert exc.value.status_code == 422


# --- MQTT command_reply dispatch ---


def _seed_reply_device(db, *, tenant_code="default", device_code="DEV-1"):
    device = _seed_device(db, tenant_code=tenant_code, device_code=device_code)
    db.add(
        DeviceCredential(
            tenant_id=device.tenant_id,
            device_id=device.id,
            secret_hash=hashed_secret(new_secret()),
        )
    )
    db.commit()
    return device


def _reply_payload(command, status="success", result=None):
    return json.dumps(
        {
            "command_id": command.command_id,
            "status": status,
            "result": {"ok": status == "success"} if result is None else result,
        }
    ).encode()


@pytest.mark.parametrize("status", ["success", "failed"])
def test_mqtt_dispatches_command_reply(db, status):
    device = _seed_reply_device(db)
    command = create_command(db, device, "noop", {}, requested_by=None)

    accepted = handle_mqtt_message(
        db,
        f"iot/v1/{device.code}/command_reply",
        _reply_payload(command, status=status),
    )

    assert accepted == 1
    db.refresh(command)
    assert command.status == status
    assert command.response == {"ok": status == "success"}
    assert command.responded_at is not None


def test_mqtt_dispatches_qualified_command_reply(db):
    device = _seed_reply_device(db, tenant_code="acme", device_code="DEV-ACME")
    command = create_command(db, device, "noop", {}, requested_by=None)

    assert (
        handle_mqtt_message(
            db,
            f"iot/v1/acme/{device.code}/command_reply",
            _reply_payload(command),
        )
        == 1
    )
    db.refresh(command)
    assert command.status == "success"


def test_mqtt_command_reply_duplicate_is_ignored(db):
    device = _seed_reply_device(db)
    command = create_command(db, device, "noop", {}, requested_by=None)
    topic = f"iot/v1/{device.code}/command_reply"

    assert handle_mqtt_message(db, topic, _reply_payload(command, result={"first": True})) == 1
    assert (
        handle_mqtt_message(
            db, topic, _reply_payload(command, status="failed", result={"second": True})
        )
        == 0
    )

    db.refresh(command)
    assert command.status == "success"
    assert command.response == {"first": True}


def test_mqtt_command_reply_after_cancel_is_ignored(db):
    device = _seed_reply_device(db)
    command = create_command(db, device, "noop", {}, requested_by=None)
    cancel_command(db, device.tenant_id, command.id)

    assert (
        handle_mqtt_message(
            db, f"iot/v1/{device.code}/command_reply", _reply_payload(command)
        )
        == 0
    )
    db.refresh(command)
    assert command.status == "cancelled"
    assert command.response is None


def test_mqtt_device_published_command_is_not_handled(db):
    device = _seed_reply_device(db)
    command = create_command(db, device, "noop", {}, requested_by=None)

    assert (
        handle_mqtt_message(
            db, f"iot/v1/{device.code}/command", _reply_payload(command)
        )
        == 0
    )
    db.refresh(command)
    assert command.status == "pending"


def test_mqtt_malformed_command_reply_is_rejected(db):
    device = _seed_reply_device(db)
    command = create_command(db, device, "noop", {}, requested_by=None)

    assert (
        handle_mqtt_message(
            db,
            f"iot/v1/{device.code}/command_reply",
            b'{"command_id": "cmd_x", "status": "maybe", "result": {}}',
        )
        == 0
    )
    db.refresh(command)
    assert command.status == "pending"


# --- schemas ---


def test_command_in_forbids_extra_and_defaults_params():
    command = CommandIn(service="set_mode")
    assert command.params == {}
    assert command.expires_at is None

    with pytest.raises(ValidationError):
        CommandIn(service="set_mode", raw={"secret": 1})

    with pytest.raises(ValidationError):
        CommandIn(service="", params={})

    with pytest.raises(ValidationError):
        CommandIn(service="set_mode", params=["bad"])


def test_command_reply_validates_status_and_result():
    reply = CommandReply(command_id="cmd_x", status="success")
    assert reply.result == {}

    with pytest.raises(ValidationError):
        CommandReply(command_id="cmd_x", status="maybe")

    with pytest.raises(ValidationError):
        CommandReply(command_id="cmd_x", status="success", result=[])


def test_command_out_serializes_stored_row(db):
    device = _seed_device(db)
    command = create_command(db, device, "set_mode", VALID_PARAMS, requested_by=7)

    out = CommandOut.model_validate(command)

    assert out.id == command.id
    assert out.command_id == command.command_id
    assert out.device_id == device.id
    assert out.service == "set_mode"
    assert out.params == VALID_PARAMS
    assert out.status == "pending"
    assert out.expires_at is not None
    assert out.response is None
    assert out.responded_at is None
    assert out.retries == 0
    assert out.error is None


# --- API ---


def _set_role_permissions(db, permissions):
    role = db.query(Role).filter_by(code="admin").one()
    role.permissions = permissions
    db.commit()


def _restrict_to_device(db, user, device_id):
    relation = db.query(UserRole).filter_by(user_id=user.id).one()
    relation.scope_type = "device"
    relation.scope_id = device_id
    db.commit()


def _headers(user):
    return {"Authorization": f"Bearer {create_access_token(user.id, user.tenant_id)}"}


def test_api_create_command(client, db, admin, auth_headers):
    device = _seed_device(db)

    response = client.post(
        f"/api/v1/devices/{device.id}/commands",
        headers=auth_headers,
        json={"service": "set_mode", "params": VALID_PARAMS},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["id"] > 0
    assert body["command_id"].startswith("cmd_")
    assert body["device_id"] == device.id
    assert body["service"] == "set_mode"
    assert body["params"] == VALID_PARAMS
    assert body["status"] == "pending"
    assert body["response"] is None
    assert body["responded_at"] is None
    assert body["retries"] == 0
    assert body["error"] is None

    row = db.get(DeviceCommand, body["id"])
    assert row is not None
    assert row.requested_by == admin.id
    assert len(_outbox(db)) == 1


def test_api_create_command_defaults_params(client, db, auth_headers):
    device = _seed_device(db)

    response = client.post(
        f"/api/v1/devices/{device.id}/commands",
        headers=auth_headers,
        json={"service": "noop"},
    )

    assert response.status_code == 201
    assert response.json()["params"] == {}


def test_api_create_command_rejects_extra_fields(client, db, auth_headers):
    device = _seed_device(db)

    response = client.post(
        f"/api/v1/devices/{device.id}/commands",
        headers=auth_headers,
        json={"service": "noop", "raw": "x"},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "VALID_BAD_INPUT"


def test_api_create_command_unknown_service_is_422(client, db, auth_headers):
    device = _seed_device(db)

    response = client.post(
        f"/api/v1/devices/{device.id}/commands",
        headers=auth_headers,
        json={"service": "missing", "params": {}},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "VALID_COMMAND_UNKNOWN_SERVICE"
    assert _commands(db) == []


def test_api_create_command_invalid_params_is_422(client, db, auth_headers):
    device = _seed_device(db)

    response = client.post(
        f"/api/v1/devices/{device.id}/commands",
        headers=auth_headers,
        json={"service": "set_mode", "params": {"mode": "bad"}},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "VALID_COMMAND_PARAMS"
    assert response.json()["details"]["field"] == "mode"
    assert _commands(db) == []


def test_api_create_command_inactive_device_is_409(client, db, auth_headers):
    device = _seed_device(db, lifecycle_status="disabled")

    response = client.post(
        f"/api/v1/devices/{device.id}/commands",
        headers=auth_headers,
        json={"service": "noop"},
    )

    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_DEVICE_STATE"
    assert _commands(db) == []


@pytest.mark.parametrize(
    "credential_kwargs",
    [
        {"with_credential": False},
        {"credential_expires_at": datetime(2020, 1, 1, tzinfo=UTC)},
        {"credential_revoked": True},
    ],
)
def test_api_create_command_requires_active_credential(
    client, db, auth_headers, credential_kwargs
):
    device = _seed_device(db, **credential_kwargs)

    response = client.post(
        f"/api/v1/devices/{device.id}/commands",
        headers=auth_headers,
        json={"service": "noop"},
    )

    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_DEVICE_CREDENTIAL"
    assert _commands(db) == []
    assert _outbox(db) == []


def test_api_create_command_same_idempotency_key_enqueues_once(
    client, db, auth_headers
):
    device = _seed_device(db)
    headers = {**auth_headers, "Idempotency-Key": "idem-1"}

    first = client.post(
        f"/api/v1/devices/{device.id}/commands",
        headers=headers,
        json={"service": "noop"},
    )
    second = client.post(
        f"/api/v1/devices/{device.id}/commands",
        headers=headers,
        json={"service": "noop"},
    )

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    assert first.json()["command_id"] == second.json()["command_id"]
    assert first.json()["idempotency_key"] == "idem-1"
    assert len(_commands(db)) == 1
    assert len(_outbox(db)) == 1


def test_api_create_command_different_idempotency_key_enqueues_twice(
    client, db, auth_headers
):
    device = _seed_device(db)

    first = client.post(
        f"/api/v1/devices/{device.id}/commands",
        headers={**auth_headers, "Idempotency-Key": "idem-1"},
        json={"service": "noop"},
    )
    second = client.post(
        f"/api/v1/devices/{device.id}/commands",
        headers={**auth_headers, "Idempotency-Key": "idem-2"},
        json={"service": "noop"},
    )

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] != second.json()["id"]
    assert len(_commands(db)) == 2
    assert len(_outbox(db)) == 2


def test_api_create_command_missing_device_is_404(client, db, auth_headers):
    response = client.post(
        "/api/v1/devices/9999/commands",
        headers=auth_headers,
        json={"service": "noop"},
    )

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_DEVICE"


def test_api_create_command_cross_tenant_device_is_403(client, db, auth_headers):
    other = _seed_device(db, tenant_code="other", device_code="DEV-OTHER")

    response = client.post(
        f"/api/v1/devices/{other.id}/commands",
        headers=auth_headers,
        json={"service": "noop"},
    )

    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"
    assert _commands(db) == []


def test_api_create_command_out_of_scope_device_is_403(client, db, admin, auth_headers):
    in_scope = _seed_device(db)
    out_of_scope = _seed_device(db, device_code="DEV-OUT")
    _restrict_to_device(db, admin, in_scope.id)

    response = client.post(
        f"/api/v1/devices/{out_of_scope.id}/commands",
        headers=auth_headers,
        json={"service": "noop"},
    )

    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"
    assert _commands(db) == []


def test_api_create_command_requires_write_permission(client, db, auth_headers):
    device = _seed_device(db)
    _set_role_permissions(db, ["device.command.read"])

    response = client.post(
        f"/api/v1/devices/{device.id}/commands",
        headers=auth_headers,
        json={"service": "noop"},
    )

    assert response.status_code == 403
    assert _commands(db) == []


def test_api_get_command(client, db, auth_headers):
    device = _seed_device(db)
    command = create_command(db, device, "set_mode", VALID_PARAMS, requested_by=None)

    response = client.get(f"/api/v1/commands/{command.id}", headers=auth_headers)

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == command.id
    assert body["command_id"] == command.command_id
    assert body["service"] == "set_mode"
    assert body["params"] == VALID_PARAMS
    assert body["status"] == "pending"


def test_api_get_command_absent_is_404(client, db, auth_headers):
    response = client.get("/api/v1/commands/9999", headers=auth_headers)

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_COMMAND"


def test_api_get_command_cross_tenant_is_403(client, db, auth_headers):
    other = _seed_device(db, tenant_code="other", device_code="DEV-OTHER")
    command = create_command(db, other, "noop", {}, requested_by=None)

    response = client.get(f"/api/v1/commands/{command.id}", headers=auth_headers)

    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_api_get_command_out_of_scope_is_403(client, db, admin, auth_headers):
    in_scope = _seed_device(db)
    out_of_scope = _seed_device(db, device_code="DEV-OUT")
    command = create_command(db, out_of_scope, "noop", {}, requested_by=None)
    _restrict_to_device(db, admin, in_scope.id)

    response = client.get(f"/api/v1/commands/{command.id}", headers=auth_headers)

    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_api_get_command_requires_read_permission(client, db, auth_headers):
    device = _seed_device(db)
    command = create_command(db, device, "noop", {}, requested_by=None)
    _set_role_permissions(db, ["device.command.write"])

    response = client.get(f"/api/v1/commands/{command.id}", headers=auth_headers)

    assert response.status_code == 403


def test_api_cancel_command(client, db, auth_headers):
    device = _seed_device(db)
    command = create_command(db, device, "noop", {}, requested_by=None)

    response = client.post(
        f"/api/v1/commands/{command.id}/cancel", headers=auth_headers
    )

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == command.id
    assert body["status"] == "cancelled"
    assert body["responded_at"] is not None
    db.refresh(command)
    assert command.status == "cancelled"


def test_api_cancel_command_terminal_state_is_409(client, db, auth_headers):
    device = _seed_device(db)
    command = create_command(db, device, "noop", {}, requested_by=None)
    command.status = "success"
    db.commit()

    response = client.post(
        f"/api/v1/commands/{command.id}/cancel", headers=auth_headers
    )

    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_COMMAND_STATE"
    db.refresh(command)
    assert command.status == "success"


def test_api_cancel_command_absent_is_404(client, db, auth_headers):
    response = client.post("/api/v1/commands/9999/cancel", headers=auth_headers)

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_COMMAND"


def test_api_cancel_command_cross_tenant_is_403(client, db, auth_headers):
    other = _seed_device(db, tenant_code="other", device_code="DEV-OTHER")
    command = create_command(db, other, "noop", {}, requested_by=None)

    response = client.post(
        f"/api/v1/commands/{command.id}/cancel", headers=auth_headers
    )

    assert response.status_code == 403
    db.refresh(command)
    assert command.status == "pending"


def test_api_cancel_command_out_of_scope_does_not_mutate(
    client, db, admin, auth_headers
):
    in_scope = _seed_device(db)
    out_of_scope = _seed_device(db, device_code="DEV-OUT")
    command = create_command(db, out_of_scope, "noop", {}, requested_by=None)
    _restrict_to_device(db, admin, in_scope.id)

    response = client.post(
        f"/api/v1/commands/{command.id}/cancel", headers=auth_headers
    )

    assert response.status_code == 403
    db.refresh(command)
    assert command.status == "pending"
    assert command.responded_at is None


def test_api_cancel_command_requires_write_permission(client, db, auth_headers):
    device = _seed_device(db)
    command = create_command(db, device, "noop", {}, requested_by=None)
    _set_role_permissions(db, ["device.command.read"])

    response = client.post(
        f"/api/v1/commands/{command.id}/cancel", headers=auth_headers
    )

    assert response.status_code == 403
    db.refresh(command)
    assert command.status == "pending"


def test_api_list_commands_newest_first(client, db, auth_headers):
    device = _seed_device(db)
    first = create_command(db, device, "noop", {}, requested_by=None)
    second = create_command(db, device, "noop", {}, requested_by=None)
    third = create_command(db, device, "noop", {}, requested_by=None)

    response = client.get(
        f"/api/v1/devices/{device.id}/commands", headers=auth_headers
    )

    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["id"] for item in items] == [third.id, second.id, first.id]
    assert all(item["device_id"] == device.id for item in items)


def test_api_list_commands_is_scoped_to_device(client, db, auth_headers):
    device = _seed_device(db)
    other = _seed_device(db, device_code="DEV-2")
    mine = create_command(db, device, "noop", {}, requested_by=None)
    create_command(db, other, "noop", {}, requested_by=None)

    response = client.get(
        f"/api/v1/devices/{device.id}/commands", headers=auth_headers
    )

    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == [mine.id]


def test_api_list_commands_limit_is_100(client, db, auth_headers):
    device = _seed_device(db)
    commands = [
        create_command(db, device, "noop", {}, requested_by=None) for _ in range(101)
    ]

    response = client.get(
        f"/api/v1/devices/{device.id}/commands", headers=auth_headers
    )

    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 100
    assert items[0]["id"] == commands[-1].id
    assert items[-1]["id"] == commands[1].id


def test_api_list_commands_missing_device_is_404(client, db, auth_headers):
    response = client.get("/api/v1/devices/9999/commands", headers=auth_headers)

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_DEVICE"


def test_api_list_commands_out_of_scope_is_403(client, db, admin, auth_headers):
    in_scope = _seed_device(db)
    out_of_scope = _seed_device(db, device_code="DEV-OUT")
    _restrict_to_device(db, admin, in_scope.id)

    response = client.get(
        f"/api/v1/devices/{out_of_scope.id}/commands", headers=auth_headers
    )

    assert response.status_code == 403


def test_api_list_commands_requires_read_permission(client, db, auth_headers):
    device = _seed_device(db)
    _set_role_permissions(db, ["device.command.write"])

    response = client.get(
        f"/api/v1/devices/{device.id}/commands", headers=auth_headers
    )

    assert response.status_code == 403


def test_command_requires_approval(db):
    from induhub.modules.approval.models import ApprovalRequest

    model = json.loads(json.dumps(MODEL))
    model["services"][2]["requires_approval"] = True
    device = _seed_device(db, device_code="APR-1", model=model)

    with pytest.raises(AppError) as exc:
        create_command(db, device, "noop", {}, requested_by=1)
    assert exc.value.code == "APPROVAL_REQUIRED"

    request = ApprovalRequest(
        tenant_id=device.tenant_id,
        kind="command",
        status="approved",
        requested_by=1,
        decided_by=2,
        payload={"device_id": device.id, "service": "noop", "params": {}},
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    db.add(request)
    db.commit()

    command = create_command(
        db, device, "noop", {}, requested_by=1, approval_id=request.id
    )
    assert command.approval_id == request.id


def test_command_maintenance_window_blocks(db):
    from datetime import datetime

    from induhub.modules.rules.models import MaintenanceWindow

    device = _seed_device(db, device_code="CMD-MW")
    now = datetime.now(UTC)
    db.add(
        MaintenanceWindow(
            tenant_id=device.tenant_id,
            name="检修",
            starts_at=now - timedelta(hours=1),
            ends_at=now + timedelta(hours=1),
            scope_type="tenant",
            write_policy="block",
            enabled=True,
        )
    )
    db.commit()
    with pytest.raises(AppError) as exc:
        create_command(db, device, "noop", {}, requested_by=1)
    assert exc.value.code == "COMMAND_MAINTENANCE_BLOCKED"


def test_command_interlock_blocks_on_telemetry(db):
    from datetime import datetime

    from induhub.modules.driver.models import DeviceCommandInterlock
    from induhub.modules.point.models import Point
    from induhub.modules.telemetry.models import ReadingLatest

    device = _seed_device(db, device_code="CMD-IL")
    point = Point(
        tenant_id=device.tenant_id,
        device_id=device.id,
        code="RUN",
        name="RUN",
        data_type="number",
    )
    db.add(point)
    db.flush()
    now = datetime.now(UTC)
    db.add(
        ReadingLatest(
            tenant_id=device.tenant_id,
            device_id=device.id,
            point_id=point.id,
            value_double=1.0,
            quality=0,
            device_ts=now,
            received_ts=now,
        )
    )
    db.add(
        DeviceCommandInterlock(
            tenant_id=device.tenant_id,
            device_id=device.id,
            service="*",
            source_point_code="RUN",
            operator="eq",
            threshold=1,
            action="block",
            message="设备运行中",
        )
    )
    db.commit()
    with pytest.raises(AppError) as exc:
        create_command(db, device, "noop", {}, requested_by=1)
    assert exc.value.code == "COMMAND_INTERLOCK_BLOCKED"
