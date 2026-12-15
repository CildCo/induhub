"""MQTT certificate authentication and ACL behaviour."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from induhub.core.config import settings
from induhub.modules.device.certificate_models import DeviceCertificate
from induhub.modules.device.models import Device
from induhub.modules.tenant.models import Tenant


def _make_ca(tmp_path: Path, name: str = "auth-ca"):
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=3650))
        .add_extension(
            x509.BasicConstraints(ca=True, path_length=None), critical=True
        )
        .sign(key, hashes.SHA256())
    )
    cert_file = tmp_path / f"{name}.crt"
    key_file = tmp_path / f"{name}.key"
    cert_file.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return certificate, cert_file, key_file


@pytest.fixture
def ca(tmp_path, monkeypatch):
    certificate, cert_file, key_file = _make_ca(tmp_path)
    monkeypatch.setattr(settings, "ca_cert_file", str(cert_file))
    monkeypatch.setattr(settings, "ca_key_file", str(key_file))
    monkeypatch.setattr(settings, "ca_key_password", None)
    monkeypatch.setattr(settings, "cert_default_days", 365)
    return certificate


def _product(client, headers, code):
    response = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": code, "name": code, "thing_model": {"properties": []}},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _device(client, headers, code):
    product = _product(client, headers, f"P-{code}")
    response = client.post(
        "/api/v1/devices",
        headers=headers,
        json={"code": code, "name": code, "product_id": product["id"]},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _certificate(client, headers, device_id):
    response = client.post(
        f"/api/v1/devices/{device_id}/certificates",
        headers=headers,
        json={},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _mqtt_user(client, username, password=""):
    return client.post(
        "/api/v1/auth/mqtt/user",
        json={"username": username, "password": password},
    )


def _acl(client, username, topic, acc):
    return client.post(
        "/api/v1/auth/mqtt/acl",
        json={"username": username, "topic": topic, "acc": acc},
    )


def _row(db, certificate_id) -> DeviceCertificate:
    row = db.get(DeviceCertificate, certificate_id)
    assert row is not None
    return row


def test_certificate_cn_authenticates_with_empty_password(
    client, auth_headers, ca
):
    device = _device(client, auth_headers, "CERT-MQTT")
    issued = _certificate(client, auth_headers, device["id"])

    response = _mqtt_user(client, issued["subject_cn"], "")

    assert response.status_code == 200, response.text
    assert response.json() == {"ok": True}


def test_revoked_certificate_is_denied(client, db, auth_headers, ca):
    device = _device(client, auth_headers, "CERT-REV")
    issued = _certificate(client, auth_headers, device["id"])

    revoked = client.post(
        f"/api/v1/devices/{device['id']}/certificates/"
        f"{issued['certificate_id']}/revoke",
        headers=auth_headers,
        json={"reason": "test"},
    )
    assert revoked.status_code == 200, revoked.text

    assert _mqtt_user(client, issued["subject_cn"]).status_code == 403
    assert (
        _acl(client, issued["subject_cn"], "iot/v1/CERT-REV/telemetry", 2).status_code
        == 403
    )


def test_expired_certificate_is_denied(client, db, auth_headers, ca):
    device = _device(client, auth_headers, "CERT-EXPMQ")
    issued = _certificate(client, auth_headers, device["id"])
    row = _row(db, issued["certificate_id"])
    row.not_after = datetime.now(UTC) - timedelta(days=1)
    db.commit()

    assert _mqtt_user(client, issued["subject_cn"]).status_code == 403
    assert (
        _acl(client, issued["subject_cn"], "iot/v1/CERT-EXPMQ/telemetry", 2).status_code
        == 403
    )


def test_not_yet_valid_certificate_is_denied(client, db, auth_headers, ca):
    device = _device(client, auth_headers, "CERT-FUTURE")
    issued = _certificate(client, auth_headers, device["id"])
    row = _row(db, issued["certificate_id"])
    row.not_before = datetime.now(UTC) + timedelta(hours=1)
    db.commit()

    assert _mqtt_user(client, issued["subject_cn"]).status_code == 403
    assert (
        _acl(client, issued["subject_cn"], "iot/v1/CERT-FUTURE/telemetry", 2).status_code
        == 403
    )


def test_disabled_device_is_denied(client, db, auth_headers, ca):
    device = _device(client, auth_headers, "CERT-DIS")
    issued = _certificate(client, auth_headers, device["id"])
    model = db.get(Device, device["id"])
    model.lifecycle_status = "disabled"
    db.commit()

    assert _mqtt_user(client, issued["subject_cn"]).status_code == 403
    assert (
        _acl(client, issued["subject_cn"], "iot/v1/CERT-DIS/telemetry", 2).status_code
        == 403
    )


def test_disabled_tenant_is_denied(client, db, auth_headers, ca, admin):
    device = _device(client, auth_headers, "CERT-TENOFF")
    issued = _certificate(client, auth_headers, device["id"])
    tenant = db.get(Tenant, admin.tenant_id)
    tenant.status = "disabled"
    db.commit()

    try:
        assert _mqtt_user(client, issued["subject_cn"]).status_code == 403
        assert (
            _acl(
                client, issued["subject_cn"], "iot/v1/CERT-TENOFF/telemetry", 2
            ).status_code
            == 403
        )
    finally:
        tenant.status = "active"
        db.commit()


def test_unknown_or_short_cn_is_denied(client, auth_headers, ca):
    assert _mqtt_user(client, "induhub-deadbeef").status_code == 403
    assert _mqtt_user(client, "not-a-certificate").status_code == 403
    assert (
        _acl(client, "induhub-deadbeef", "iot/v1/ANY/telemetry", 2).status_code == 403
    )


def test_certificate_acl_allows_only_own_topics(client, auth_headers, ca):
    device = _device(client, auth_headers, "CERT-ACL")
    issued = _certificate(client, auth_headers, device["id"])
    cn = issued["subject_cn"]

    own = _acl(client, cn, "iot/v1/CERT-ACL/telemetry", 2)
    assert own.status_code == 200, own.text

    own_subscribe = _acl(client, cn, "iot/v1/default/CERT-ACL/#", 4)
    assert own_subscribe.status_code == 200, own_subscribe.text

    other_device = _acl(client, cn, "iot/v1/OTHER-DEV/telemetry", 2)
    assert other_device.status_code == 403

    other_tenant = _acl(client, cn, "iot/v1/other-tenant/CERT-ACL/telemetry", 2)
    assert other_tenant.status_code == 403

    internal = _acl(client, cn, "iot.internal.readings", 2)
    assert internal.status_code == 403


def test_certificate_acl_denies_another_tenant_device(
    client, db, auth_headers, ca
):
    from induhub.modules.tenant.schemas import TenantCreate
    from induhub.modules.tenant.service import create_tenant

    # A default-tenant device and a different tenant's device share no topics.
    device = _device(client, auth_headers, "CERT-SCOPE")
    issued = _certificate(client, auth_headers, device["id"])

    create_tenant(
        db,
        TenantCreate(
            code="MQTTO",
            name="MQTTO",
            admin_username="mqttother",
            admin_password="mqttother123",
        ),
    )
    token = client.post(
        "/api/v1/auth/login",
        json={"username": "mqttother", "password": "mqttother123"},
    ).json()["access_token"]
    other_headers = {"Authorization": f"Bearer {token}"}
    other_device = _device(client, other_headers, "CERT-SCOPE")

    denied = _acl(
        client,
        issued["subject_cn"],
        f"iot/v1/MQTTO/{other_device['code']}/telemetry",
        2,
    )
    assert denied.status_code == 403


def test_password_auth_is_unchanged(client, auth_headers, ca):
    device = _device(client, auth_headers, "PW-DEV")
    credential = client.post(
        f"/api/v1/devices/{device['id']}/credentials", headers=auth_headers
    )
    assert credential.status_code == 201, credential.text
    secret = credential.json()["secret"]

    ok = _mqtt_user(client, device["code"], secret)
    assert ok.status_code == 200, ok.text

    wrong = _mqtt_user(client, device["code"], "wrong")
    assert wrong.status_code == 403

    empty = _mqtt_user(client, device["code"], "")
    assert empty.status_code == 403


def test_password_device_with_induhub_prefix_still_works(client, auth_headers, ca):
    """A legal device code starting ``induhub-`` must not be diverted to the
    certificate path; only the exact ``induhub-<32 hex>`` CN shape is."""
    device = _device(client, auth_headers, "induhub-foo")
    credential = client.post(
        f"/api/v1/devices/{device['id']}/credentials", headers=auth_headers
    )
    assert credential.status_code == 201, credential.text
    secret = credential.json()["secret"]

    authenticated = _mqtt_user(client, "induhub-foo", secret)
    assert authenticated.status_code == 200, authenticated.text

    allowed = _acl(client, "induhub-foo", "iot/v1/induhub-foo/telemetry", 2)
    assert allowed.status_code == 200, allowed.text

    # The prefix alone is not a certificate identity.
    from induhub.modules.ingest_router import _is_certificate_cn

    assert _is_certificate_cn("induhub-foo") is False
    assert _is_certificate_cn("induhub-" + "A" * 32) is False
    assert _is_certificate_cn("induhub-" + "a" * 32) is True


def test_password_device_with_exact_certificate_cn_code_uses_password_path(
    client, auth_headers, ca
):
    """A device code with the exact issued-CN shape keeps password auth.

    ``induhub-<32 hex>`` is a legal device code. The normal device lookup must
    win over the certificate resolver; otherwise a password device would be
    locked out (or a missing credential silently accepted).
    """
    from induhub.modules.ingest_router import _is_certificate_cn

    code = "induhub-" + "a" * 32
    assert _is_certificate_cn(code) is True

    device = _device(client, auth_headers, code)
    credential = client.post(
        f"/api/v1/devices/{device['id']}/credentials", headers=auth_headers
    )
    assert credential.status_code == 201, credential.text
    secret = credential.json()["secret"]

    authenticated = _mqtt_user(client, code, secret)
    assert authenticated.status_code == 200, authenticated.text
    allowed = _acl(client, code, f"iot/v1/{code}/telemetry", 2)
    assert allowed.status_code == 200, allowed.text

    revoked = client.post(
        f"/api/v1/devices/{device['id']}/credentials/"
        f"{credential.json()['credential_id']}/revoke",
        headers=auth_headers,
        json={},
    )
    assert revoked.status_code == 200, revoked.text

    # With no active credential the password path denies; it must not fall
    # back to the certificate resolver and grant access anyway.
    denied = _acl(client, code, f"iot/v1/{code}/telemetry", 2)
    assert denied.status_code == 403, denied.text


def test_platform_account_with_empty_password_is_denied(client):
    response = _mqtt_user(client, settings.mqtt_platform_username, "")
    assert response.status_code == 403


def test_certificate_cn_cannot_impersonate_platform_account(
    client, db, auth_headers, ca, admin, monkeypatch
):
    device = _device(client, auth_headers, "CERT-PLATFORM")
    fake_cn = "induhub-" + "a" * 32
    # Give the platform account a name that has the certificate CN shape to
    # prove the explicit platform exclusion, not just the regex, protects it.
    monkeypatch.setattr(settings, "mqtt_platform_username", fake_cn)
    now = datetime.now(UTC)
    row = DeviceCertificate(
        tenant_id=admin.tenant_id,
        device_id=device["id"],
        name="platform",
        serial="f" * 32,
        subject_cn=fake_cn,
        fingerprint_sha256="e" * 64,
        not_before=now,
        not_after=now + timedelta(days=30),
        status="active",
        created_at=now,
    )
    db.add(row)
    db.commit()

    from induhub.modules.ingest_router import _certificate_for_cn, _is_certificate_cn

    # Even a forged certificate row cannot make the platform name resolvable
    # as a certificate identity, so an empty password can never authenticate.
    assert _is_certificate_cn(fake_cn) is False
    assert _certificate_for_cn(db, fake_cn) is None
    assert _mqtt_user(client, fake_cn, "").status_code == 403
