"""Certificate API: issue/list/revoke/rotate, scoping and CA exposure."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from sqlalchemy import select

from induhub.core.config import settings
from induhub.modules.device.certificate_models import DeviceCertificate
from induhub.modules.device.models import Device
from induhub.modules.product.models import Product

METADATA_KEYS = {
    "id",
    "name",
    "serial",
    "subject_cn",
    "fingerprint_sha256",
    "not_before",
    "not_after",
    "status",
    "revoked_at",
    "revoke_reason",
    "created_at",
}


def _make_ca(
    tmp_path: Path,
    name: str = "api-ca",
    *,
    not_before: datetime | None = None,
    not_after: datetime | None = None,
):
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(not_before or now - timedelta(days=1))
        .not_valid_after(not_after or now + timedelta(days=3650))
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


def _product(client, headers, code="CERTP"):
    response = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": code, "name": code, "thing_model": {"properties": []}},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _device(client, headers, code, product_id):
    response = client.post(
        "/api/v1/devices",
        headers=headers,
        json={"code": code, "name": code, "product_id": product_id},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _seed_device(client, headers, code="CERT-D"):
    product = _product(client, headers, f"P-{code}")
    return _device(client, headers, code, product["id"])


def _issue(client, headers, device_id, **body):
    return client.post(
        f"/api/v1/devices/{device_id}/certificates",
        headers=headers,
        json=body or None,
    )


def _tenant_headers(client, db, code, username):
    from induhub.modules.tenant.schemas import TenantCreate
    from induhub.modules.tenant.service import create_tenant

    create_tenant(
        db,
        TenantCreate(
            code=code,
            name=code,
            admin_username=username,
            admin_password=f"{username}123",
        ),
    )
    token = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": f"{username}123"},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_issue_list_revoke_and_rotate(client, db, auth_headers, ca):
    device = _seed_device(client, auth_headers)

    issued = _issue(client, auth_headers, device["id"], name="primary")
    assert issued.status_code == 201, issued.text
    body = issued.json()
    assert set(body) == {
        "certificate_id",
        "name",
        "serial",
        "subject_cn",
        "fingerprint_sha256",
        "certificate_pem",
        "private_key_pem",
        "not_before",
        "not_after",
    }
    assert body["name"] == "primary"
    assert body["subject_cn"] == f"induhub-{body['serial']}"
    assert body["private_key_pem"].count("BEGIN PRIVATE KEY") == 1
    assert "BEGIN CERTIFICATE" in body["certificate_pem"]
    leaf = x509.load_pem_x509_certificate(
        body["certificate_pem"].encode("ascii")
    )
    assert ca.public_key().verify(
        leaf.signature,
        leaf.tbs_certificate_bytes,
        ec.ECDSA(leaf.signature_hash_algorithm),
    ) is None

    listed = client.get(
        f"/api/v1/devices/{device['id']}/certificates", headers=auth_headers
    )
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert len(items) == 1
    assert set(items[0]) == METADATA_KEYS
    assert items[0]["id"] == body["certificate_id"]
    assert items[0]["status"] == "active"
    assert items[0]["revoked_at"] is None
    assert "private_key_pem" not in items[0]
    assert "PRIVATE KEY" not in listed.text

    revoked = client.post(
        f"/api/v1/devices/{device['id']}/certificates/"
        f"{body['certificate_id']}/revoke",
        headers=auth_headers,
        json={"reason": "lost device"},
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json() == {"revoked": True}

    listed = client.get(
        f"/api/v1/devices/{device['id']}/certificates", headers=auth_headers
    ).json()["items"]
    assert listed[0]["status"] == "revoked"
    assert listed[0]["revoke_reason"] == "lost device"
    assert listed[0]["revoked_at"] is not None

    rotated = client.post(
        f"/api/v1/devices/{device['id']}/certificates/"
        f"{body['certificate_id']}/rotate",
        headers=auth_headers,
        json={"name": "rotated", "validity_days": 30, "revoke_old": True},
    )
    assert rotated.status_code == 201, rotated.text
    new_body = rotated.json()
    assert new_body["name"] == "rotated"
    assert new_body["serial"] != body["serial"]
    assert new_body["private_key_pem"].count("BEGIN PRIVATE KEY") == 1

    rows = client.get(
        f"/api/v1/devices/{device['id']}/certificates", headers=auth_headers
    ).json()["items"]
    assert len(rows) == 2
    by_serial = {row["serial"]: row for row in rows}
    assert by_serial[body["serial"]]["status"] == "revoked"
    assert by_serial[new_body["serial"]]["status"] == "active"


def test_rotate_keeps_old_active_by_default(client, auth_headers, ca):
    device = _seed_device(client, auth_headers, "CERT-KEEP")
    old = _issue(client, auth_headers, device["id"]).json()

    rotated = client.post(
        f"/api/v1/devices/{device['id']}/certificates/"
        f"{old['certificate_id']}/rotate",
        headers=auth_headers,
        json={},
    )
    assert rotated.status_code == 201, rotated.text

    rows = client.get(
        f"/api/v1/devices/{device['id']}/certificates", headers=auth_headers
    ).json()["items"]
    by_id = {row["id"]: row for row in rows}
    assert by_id[old["certificate_id"]]["status"] == "active"
    assert len(rows) == 2


@pytest.mark.parametrize(
    "body",
    [
        {"name": ""},
        {"name": "x" * 65},
        {"validity_days": 0},
        {"validity_days": 3651},
    ],
)
def test_issue_validation_is_422(client, auth_headers, ca, body):
    device = _seed_device(client, auth_headers, "CERT-BAD")
    response = _issue(client, auth_headers, device["id"], **body)
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "VALID_BAD_INPUT"


def test_issue_unknown_field_is_rejected(client, auth_headers, ca):
    device = _seed_device(client, auth_headers, "CERT-EXTRA")
    response = client.post(
        f"/api/v1/devices/{device['id']}/certificates",
        headers=auth_headers,
        json={"name": "ok", "private_key": "leak"},
    )
    assert response.status_code == 422, response.text


def test_cross_tenant_device_is_denied(client, db, auth_headers, ca):
    other = _tenant_headers(client, db, "CERTTEN", "certtenant")
    device = _seed_device(client, other, "CERT-OTHER")

    listed = client.get(
        f"/api/v1/devices/{device['id']}/certificates", headers=auth_headers
    )
    assert listed.status_code == 403
    assert listed.json()["code"] == "PERM_DENIED"

    issued = _issue(client, auth_headers, device["id"])
    assert issued.status_code == 403
    assert issued.json()["code"] == "PERM_DENIED"


def test_certificate_from_another_device_is_not_found(client, auth_headers, ca):
    first = _seed_device(client, auth_headers, "CERT-A")
    second = _seed_device(client, auth_headers, "CERT-B")
    issued = _issue(client, auth_headers, first["id"]).json()

    revoked = client.post(
        f"/api/v1/devices/{second['id']}/certificates/"
        f"{issued['certificate_id']}/revoke",
        headers=auth_headers,
        json={"reason": "wrong device"},
    )
    assert revoked.status_code == 404, revoked.text
    assert revoked.json()["code"] == "NOT_FOUND_CERTIFICATE"

    rotated = client.post(
        f"/api/v1/devices/{second['id']}/certificates/"
        f"{issued['certificate_id']}/rotate",
        headers=auth_headers,
        json={},
    )
    assert rotated.status_code == 404, rotated.text


def test_missing_device_is_404(client, auth_headers, ca):
    response = client.get(
        "/api/v1/devices/999999/certificates", headers=auth_headers
    )
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_DEVICE"


def test_expired_status_is_derived_at_read(client, db, auth_headers, ca):
    device = _seed_device(client, auth_headers, "CERT-EXP")
    issued = _issue(client, auth_headers, device["id"]).json()

    row = db.scalar(
        select(DeviceCertificate).where(
            DeviceCertificate.id == issued["certificate_id"]
        )
    )
    row.not_after = datetime.now(UTC) - timedelta(days=1)
    db.commit()

    items = client.get(
        f"/api/v1/devices/{device['id']}/certificates", headers=auth_headers
    ).json()["items"]
    assert items[0]["status"] == "expired"


def test_ca_endpoint_returns_only_the_certificate(client, auth_headers, ca):
    response = client.get("/api/v1/x509/ca", headers=auth_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"certificate_pem"}
    assert "BEGIN CERTIFICATE" in body["certificate_pem"]
    assert "PRIVATE KEY" not in response.text
    served = x509.load_pem_x509_certificate(
        body["certificate_pem"].encode("ascii")
    )
    assert served.subject == ca.subject


def test_ca_endpoint_does_not_require_the_private_key(
    client, auth_headers, ca, monkeypatch
):
    """The public download works even when only the certificate is mounted."""
    monkeypatch.setattr(settings, "ca_key_file", None)

    response = client.get("/api/v1/x509/ca", headers=auth_headers)

    assert response.status_code == 200, response.text
    assert "BEGIN CERTIFICATE" in response.json()["certificate_pem"]


def test_issue_and_rotate_reject_lifetime_beyond_ca(
    client, auth_headers, tmp_path, monkeypatch
):
    now = datetime.now(UTC)
    _, cert_file, key_file = _make_ca(
        tmp_path,
        "short-api-ca",
        not_before=now - timedelta(days=1),
        not_after=now + timedelta(days=20),
    )
    monkeypatch.setattr(settings, "ca_cert_file", str(cert_file))
    monkeypatch.setattr(settings, "ca_key_file", str(key_file))
    monkeypatch.setattr(settings, "ca_key_password", None)

    device = _seed_device(client, auth_headers, "CERT-LIFETIME")
    short = _issue(client, auth_headers, device["id"], validity_days=1)
    assert short.status_code == 201, short.text

    too_long = _issue(client, auth_headers, device["id"], validity_days=30)
    assert too_long.status_code == 422, too_long.text
    assert too_long.json()["code"] == "VALID_CERTIFICATE_LIFETIME"

    rotated = client.post(
        f"/api/v1/devices/{device['id']}/certificates/"
        f"{short.json()['certificate_id']}/rotate",
        headers=auth_headers,
        json={"validity_days": 30},
    )
    assert rotated.status_code == 422, rotated.text
    assert rotated.json()["code"] == "VALID_CERTIFICATE_LIFETIME"


def test_missing_ca_returns_503(client, auth_headers, monkeypatch):
    device_product = _product(client, auth_headers, "P-CERT-503")
    device = _device(client, auth_headers, "CERT-503", device_product["id"])
    monkeypatch.setattr(settings, "ca_cert_file", None)
    monkeypatch.setattr(settings, "ca_key_file", None)

    issued = _issue(client, auth_headers, device["id"])
    assert issued.status_code == 503
    assert issued.json()["code"] == "X509_UNAVAILABLE"

    ca_response = client.get("/api/v1/x509/ca", headers=auth_headers)
    assert ca_response.status_code == 503
    assert ca_response.json()["code"] == "X509_UNAVAILABLE"


def test_issue_persists_created_by(client, db, auth_headers, ca, admin):
    device = _seed_device(client, auth_headers, "CERT-CREATOR")
    issued = _issue(client, auth_headers, device["id"]).json()

    row = db.get(DeviceCertificate, issued["certificate_id"])
    assert row is not None
    assert row.created_by == admin.id
    # Sanity: the device row is reachable and belongs to the admin's tenant.
    model = db.get(Device, device["id"])
    assert isinstance(model, Device)
    product = db.get(Product, model.product_id)
    assert product is not None


def _limited_headers(db, admin):
    """A tenant user that may read devices but has no certificate permission."""
    from induhub.core.security import create_access_token, hash_password
    from induhub.modules.iam.models import Role, User, UserRole

    role = Role(
        tenant_id=admin.tenant_id,
        code="certlimited",
        name="certlimited",
        permissions=["device.device.read"],
    )
    user = User(
        tenant_id=admin.tenant_id,
        username="certlimited",
        email="certlimited@example.com",
        password_hash=hash_password("certlimited123"),
        status="active",
    )
    db.add_all([role, user])
    db.flush()
    db.add(
        UserRole(
            tenant_id=admin.tenant_id,
            user_id=user.id,
            role_id=role.id,
            scope_type="tenant",
            scope_id=admin.tenant_id,
        )
    )
    db.commit()
    return {"Authorization": f"Bearer {create_access_token(user.id, user.tenant_id)}"}


def test_user_without_certificate_permission_is_403(
    client, db, auth_headers, admin, ca
):
    device = _seed_device(client, auth_headers, "CERT-PERM")
    issued = _issue(client, auth_headers, device["id"]).json()
    limited = _limited_headers(db, admin)

    assert (
        client.get(
            f"/api/v1/devices/{device['id']}/certificates", headers=limited
        ).status_code
        == 403
    )
    assert _issue(client, limited, device["id"]).status_code == 403
    assert (
        client.post(
            f"/api/v1/devices/{device['id']}/certificates/"
            f"{issued['certificate_id']}/revoke",
            headers=limited,
            json={},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/devices/{device['id']}/certificates/"
            f"{issued['certificate_id']}/rotate",
            headers=limited,
            json={},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/x509/ca", headers=limited).status_code == 403


def test_ca_unavailable_blocks_rotate_but_not_revoke(
    client, db, auth_headers, ca, monkeypatch
):
    device = _seed_device(client, auth_headers, "CERT-CA503")
    issued = _issue(client, auth_headers, device["id"]).json()
    monkeypatch.setattr(settings, "ca_cert_file", None)
    monkeypatch.setattr(settings, "ca_key_file", None)

    rotated = client.post(
        f"/api/v1/devices/{device['id']}/certificates/"
        f"{issued['certificate_id']}/rotate",
        headers=auth_headers,
        json={},
    )
    assert rotated.status_code == 503, rotated.text
    assert rotated.json()["code"] == "X509_UNAVAILABLE"

    # Revocation must remain possible while the CA key is offline; it does not
    # sign anything and intentionally does not load the CA.
    revoked = client.post(
        f"/api/v1/devices/{device['id']}/certificates/"
        f"{issued['certificate_id']}/revoke",
        headers=auth_headers,
        json={"reason": "ca offline"},
    )
    assert revoked.status_code == 200, revoked.text
    items = client.get(
        f"/api/v1/devices/{device['id']}/certificates", headers=auth_headers
    ).json()["items"]
    assert items[0]["status"] == "revoked"


def test_blank_revoke_reason_is_stored_as_null(client, db, auth_headers, ca):
    device = _seed_device(client, auth_headers, "CERT-BLANK")
    issued = _issue(client, auth_headers, device["id"]).json()

    response = client.post(
        f"/api/v1/devices/{device['id']}/certificates/"
        f"{issued['certificate_id']}/revoke",
        headers=auth_headers,
        json={"reason": "   "},
    )
    assert response.status_code == 200, response.text

    row = db.get(DeviceCertificate, issued["certificate_id"])
    db.refresh(row)
    assert row.revoke_reason is None


@pytest.mark.parametrize("lifecycle_status", ["disabled", "retired"])
def test_disabled_or_retired_device_cannot_issue_or_rotate(
    client, db, auth_headers, ca, lifecycle_status
):
    device = _seed_device(client, auth_headers, f"CERT-{lifecycle_status.upper()}")
    issued = _issue(client, auth_headers, device["id"]).json()

    model = db.get(Device, device["id"])
    model.lifecycle_status = lifecycle_status
    db.commit()

    issued_again = _issue(client, auth_headers, device["id"])
    assert issued_again.status_code == 409, issued_again.text
    assert issued_again.json()["code"] == "CONFLICT_DEVICE_STATE"

    rotated = client.post(
        f"/api/v1/devices/{device['id']}/certificates/"
        f"{issued['certificate_id']}/rotate",
        headers=auth_headers,
        json={},
    )
    assert rotated.status_code == 409, rotated.text
    assert rotated.json()["code"] == "CONFLICT_DEVICE_STATE"


def test_delete_device_with_certificate_under_foreign_keys(
    db, admin, auth_headers, ca
):
    """Deleting a pre-registered device also removes its certificate rows.

    The default test engine does not enable ``PRAGMA foreign_keys``; this test
    turns it on so a missing child delete would fail the device delete.
    """
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, text
    from sqlalchemy import event as sa_event
    from sqlalchemy.orm import sessionmaker

    from induhub.core.db import get_db
    from induhub.main import app

    db.commit()
    engine = create_engine(
        db.get_bind().url, connect_args={"check_same_thread": False}
    )

    @sa_event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as fk_client:
            with session_factory() as session:
                assert session.execute(text("PRAGMA foreign_keys")).scalar() == 1

            product = fk_client.post(
                "/api/v1/products",
                headers=auth_headers,
                json={
                    "code": "P-DELCERT",
                    "name": "P-DELCERT",
                    "auto_activate": False,
                    "thing_model": {"properties": []},
                },
            ).json()
            device = fk_client.post(
                "/api/v1/devices",
                headers=auth_headers,
                json={
                    "code": "DELCERT-D",
                    "name": "DELCERT-D",
                    "product_id": product["id"],
                },
            ).json()
            assert device["lifecycle_status"] == "pre_registered"
            issued = fk_client.post(
                f"/api/v1/devices/{device['id']}/certificates",
                headers=auth_headers,
                json={},
            )
            assert issued.status_code == 201, issued.text

            response = fk_client.delete(
                f"/api/v1/devices/{device['id']}", headers=auth_headers
            )
            assert response.status_code == 200, response.text
            assert response.json() == {"deleted": True}

            with session_factory() as session:
                assert session.get(Device, device["id"]) is None
                assert (
                    session.query(DeviceCertificate)
                    .filter_by(device_id=device["id"])
                    .count()
                    == 0
                )
    finally:
        app.dependency_overrides.clear()
        engine.dispose()

