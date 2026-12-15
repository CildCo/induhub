"""Device X.509 certificate model, CA loading and signing lifecycle."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import sqlalchemy as sa
from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from sqlalchemy.exc import IntegrityError

from induhub.core.config import settings
from induhub.core.errors import AppError
from induhub.modules.device import certificate_service
from induhub.modules.device.certificate_models import DeviceCertificate
from induhub.modules.device.certificate_service import (
    create_certificate,
    list_certificates,
    revoke_certificate,
    rotate_certificate,
)
from induhub.modules.device.models import Device
from induhub.modules.device.x509 import (
    IssuedCertificate,
    X509Unavailable,
    certificate_status,
    fingerprint_sha256,
    issue_certificate,
    load_ca,
    load_ca_certificate,
)
from induhub.modules.product.models import Product
from induhub.modules.tenant.models import Tenant

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
BACKEND = Path(__file__).resolve().parents[1]
REVISION = "0012_p2a_device_certificates"
PREVIOUS = "0011_p1c1_drivers"


@dataclass(frozen=True)
class CAFixture:
    certificate: x509.Certificate
    key: ec.EllipticCurvePrivateKey
    cert_file: Path
    key_file: Path


def _make_ca(
    tmp_path: Path,
    name: str,
    *,
    ca: bool = True,
    key: ec.EllipticCurvePrivateKey | None = None,
    password: str | None = None,
    not_before: datetime | None = None,
    not_after: datetime | None = None,
    key_usage: x509.KeyUsage | None = None,
) -> CAFixture:
    key = key or ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    created_at = datetime.now(UTC)
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(
            not_before or created_at - timedelta(days=3650)
        )
        .not_valid_after(not_after or created_at + timedelta(days=3650))
        .add_extension(
            x509.BasicConstraints(ca=ca, path_length=None), critical=True
        )
    )
    if key_usage is not None:
        builder = builder.add_extension(key_usage, critical=True)
    certificate = builder.sign(key, hashes.SHA256())
    cert_file = tmp_path / f"{name}.crt"
    key_file = tmp_path / f"{name}.key"
    cert_file.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    encryption: serialization.KeySerializationEncryption
    if password is None:
        encryption = serialization.NoEncryption()
    else:
        encryption = serialization.BestAvailableEncryption(password.encode("utf-8"))
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            encryption,
        )
    )
    return CAFixture(certificate, key, cert_file, key_file)


@pytest.fixture
def ca(tmp_path, monkeypatch):
    test_ca = _make_ca(tmp_path, "test-ca")
    monkeypatch.setattr(settings, "ca_cert_file", str(test_ca.cert_file))
    monkeypatch.setattr(settings, "ca_key_file", str(test_ca.key_file))
    monkeypatch.setattr(settings, "ca_key_password", None)
    monkeypatch.setattr(settings, "cert_default_days", 365)
    return test_ca


def _tenant_device(db, code: str = "tenant-a") -> tuple[Tenant, Device]:
    tenant = Tenant(code=code, name=code)
    db.add(tenant)
    db.flush()
    product = Product(tenant_id=tenant.id, code=f"{code}-product", name=code)
    db.add(product)
    db.flush()
    device = Device(
        tenant_id=tenant.id,
        product_id=product.id,
        code=f"{code}-device",
        name=code,
    )
    db.add(device)
    db.commit()
    return tenant, device


def _load(certificate_pem: str) -> x509.Certificate:
    return x509.load_pem_x509_certificate(certificate_pem.encode("ascii"))


def _verify_chain(ca_cert: x509.Certificate, leaf: x509.Certificate) -> None:
    ca_cert.public_key().verify(
        leaf.signature,
        leaf.tbs_certificate_bytes,
        ec.ECDSA(leaf.signature_hash_algorithm),
    )


def test_issue_certificate_verifies_chain_and_metadata(ca):
    issued = issue_certificate(
        ca.certificate, ca.key, "default", "dev-1", "primary", 30, now=NOW
    )
    leaf = _load(issued.certificate_pem)

    _verify_chain(ca.certificate, leaf)
    assert isinstance(leaf.public_key(), ec.EllipticCurvePublicKey)
    assert leaf.public_key().curve.name == "secp256r1"

    cn = leaf.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value
    assert cn == f"induhub-{issued.serial}"
    assert cn == issued.subject_cn
    assert len(cn) <= 64
    assert re.fullmatch(r"[0-9a-f]{32}", issued.serial)

    basic = leaf.extensions.get_extension_for_class(x509.BasicConstraints).value
    assert basic.ca is False
    usage = leaf.extensions.get_extension_for_class(x509.KeyUsage).value
    assert usage.digital_signature is True
    assert usage.key_encipherment is False
    assert usage.key_cert_sign is False
    eku = leaf.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    assert ExtendedKeyUsageOID.CLIENT_AUTH in eku

    san = leaf.extensions.get_extension_for_class(
        x509.SubjectAlternativeName
    ).value
    assert san.get_values_for_type(x509.DNSName) == ["dev-1"]

    assert leaf.not_valid_before_utc == NOW - timedelta(minutes=5)
    assert leaf.not_valid_after_utc == NOW + timedelta(days=30)

    expected_fingerprint = hashlib.sha256(
        leaf.public_bytes(serialization.Encoding.DER)
    ).hexdigest()
    assert issued.fingerprint_sha256 == expected_fingerprint
    assert fingerprint_sha256(issued.certificate_pem) == expected_fingerprint
    assert issued.fingerprint_sha256 == issued.fingerprint_sha256.lower()

    private_key = serialization.load_pem_private_key(
        issued.private_key_pem.encode("ascii"), password=None
    )
    assert isinstance(private_key, ec.EllipticCurvePrivateKey)
    assert private_key.key_size == 256
    assert (
        private_key.public_key().public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        == leaf.public_key().public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    assert "PRIVATE KEY" not in repr(issued)


def test_issue_certificate_omits_san_for_non_dns_device_code(ca):
    issued = issue_certificate(
        ca.certificate, ca.key, "default", "dev_1", "primary", 30, now=NOW
    )
    leaf = _load(issued.certificate_pem)
    with pytest.raises(x509.ExtensionNotFound):
        leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName)


def test_certificate_table_has_no_private_key_column():
    column_names = {column.name for column in DeviceCertificate.__table__.columns}
    assert column_names == {
        "id",
        "tenant_id",
        "device_id",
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
        "created_by",
    }
    assert not any("private" in name for name in column_names)


def test_missing_ca_configuration_is_503(db, monkeypatch):
    tenant, device = _tenant_device(db)
    monkeypatch.setattr(settings, "ca_cert_file", None)
    monkeypatch.setattr(settings, "ca_key_file", None)

    with pytest.raises(AppError) as exc:
        create_certificate(db, tenant.id, device.id)

    assert exc.value.code == "X509_UNAVAILABLE"
    assert exc.value.status_code == 503


def test_non_ca_certificate_is_rejected(tmp_path):
    test_ca = _make_ca(tmp_path, "leaf", ca=False)

    with pytest.raises(X509Unavailable):
        load_ca(str(test_ca.cert_file), str(test_ca.key_file), None)


def _no_signing_key_usage() -> x509.KeyUsage:
    return x509.KeyUsage(
        digital_signature=False,
        content_commitment=False,
        key_encipherment=False,
        data_encipherment=False,
        key_agreement=False,
        key_cert_sign=False,
        crl_sign=False,
        encipher_only=False,
        decipher_only=False,
    )


def test_expired_ca_is_rejected(tmp_path):
    now = datetime.now(UTC)
    test_ca = _make_ca(
        tmp_path,
        "expired-ca",
        not_before=now - timedelta(days=10),
        not_after=now - timedelta(days=1),
    )

    with pytest.raises(X509Unavailable):
        load_ca(str(test_ca.cert_file), str(test_ca.key_file), None)
    with pytest.raises(X509Unavailable):
        load_ca_certificate(str(test_ca.cert_file))


def test_not_yet_valid_ca_is_rejected(tmp_path):
    now = datetime.now(UTC)
    test_ca = _make_ca(
        tmp_path,
        "future-ca",
        not_before=now + timedelta(days=1),
        not_after=now + timedelta(days=365),
    )

    with pytest.raises(X509Unavailable):
        load_ca(str(test_ca.cert_file), str(test_ca.key_file), None)
    with pytest.raises(X509Unavailable):
        load_ca_certificate(str(test_ca.cert_file))


def test_ca_without_key_cert_sign_is_rejected(tmp_path):
    test_ca = _make_ca(
        tmp_path, "no-keycertsign", key_usage=_no_signing_key_usage()
    )

    with pytest.raises(X509Unavailable):
        load_ca(str(test_ca.cert_file), str(test_ca.key_file), None)
    with pytest.raises(X509Unavailable):
        load_ca_certificate(str(test_ca.cert_file))


def test_unsupported_ca_certificate_algorithm_is_503(tmp_path, monkeypatch):
    test_ca = _make_ca(tmp_path, "unsupported-alg")

    def unsupported(_bytes: bytes):
        raise UnsupportedAlgorithm("unsupported certificate algorithm")

    monkeypatch.setattr(x509, "load_pem_x509_certificate", unsupported)

    with pytest.raises(X509Unavailable):
        load_ca(str(test_ca.cert_file), str(test_ca.key_file), None)
    with pytest.raises(X509Unavailable):
        load_ca_certificate(str(test_ca.cert_file))


def test_issue_rejects_leaf_outside_ca_validity(tmp_path):
    now = datetime.now(UTC)
    short_ca = _make_ca(
        tmp_path,
        "short-ca",
        not_before=now - timedelta(days=1),
        not_after=now + timedelta(days=10),
    )

    with pytest.raises(AppError) as exc:
        issue_certificate(
            short_ca.certificate,
            short_ca.key,
            "default",
            "dev-1",
            "primary",
            30,
            now=now,
        )
    assert exc.value.code == "VALID_CERTIFICATE_LIFETIME"
    assert exc.value.status_code == 422

    future_ca = _make_ca(
        tmp_path,
        "future-issue-ca",
        not_before=now + timedelta(hours=1),
        not_after=now + timedelta(days=10),
    )
    with pytest.raises(AppError) as exc:
        issue_certificate(
            future_ca.certificate,
            future_ca.key,
            "default",
            "dev-1",
            "primary",
            1,
            now=now,
        )
    assert exc.value.code == "VALID_CERTIFICATE_LIFETIME"
    assert exc.value.status_code == 422


def test_fresh_ca_clamps_leaf_not_before(tmp_path):
    now = datetime.now(UTC)
    fresh_ca = _make_ca(
        tmp_path,
        "fresh-ca",
        not_before=now - timedelta(minutes=1),
        not_after=now + timedelta(days=365),
    )
    issued = issue_certificate(
        fresh_ca.certificate,
        fresh_ca.key,
        "default",
        "dev-fresh",
        "primary",
        30,
        now=now,
    )
    leaf = x509.load_pem_x509_certificate(
        issued.certificate_pem.encode("utf-8")
    )
    assert leaf.not_valid_before_utc >= fresh_ca.certificate.not_valid_before_utc


def _configure_ca(monkeypatch, test_ca: CAFixture) -> None:
    monkeypatch.setattr(settings, "ca_cert_file", str(test_ca.cert_file))
    monkeypatch.setattr(settings, "ca_key_file", str(test_ca.key_file))
    monkeypatch.setattr(settings, "ca_key_password", None)
    monkeypatch.setattr(settings, "cert_default_days", 365)


def test_create_certificate_rejects_days_beyond_ca_lifetime(
    db, tmp_path, monkeypatch
):
    now = datetime.now(UTC)
    short_ca = _make_ca(
        tmp_path,
        "create-lifetime-ca",
        not_before=now - timedelta(days=1),
        not_after=now + timedelta(days=10),
    )
    _configure_ca(monkeypatch, short_ca)
    tenant, device = _tenant_device(db, "lifetime-create")

    with pytest.raises(AppError) as exc:
        create_certificate(db, tenant.id, device.id, validity_days=30)

    assert exc.value.code == "VALID_CERTIFICATE_LIFETIME"
    assert exc.value.status_code == 422


def test_rotate_certificate_rejects_days_beyond_ca_lifetime(
    db, tmp_path, monkeypatch
):
    now = datetime.now(UTC)
    short_ca = _make_ca(
        tmp_path,
        "rotate-lifetime-ca",
        not_before=now - timedelta(days=1),
        not_after=now + timedelta(days=20),
    )
    _configure_ca(monkeypatch, short_ca)
    tenant, device = _tenant_device(db, "lifetime-rotate")
    _issued, row = create_certificate(
        db, tenant.id, device.id, validity_days=1
    )

    with pytest.raises(AppError) as exc:
        rotate_certificate(
            db, tenant.id, device.id, row.id, validity_days=30
        )

    assert exc.value.code == "VALID_CERTIFICATE_LIFETIME"
    assert exc.value.status_code == 422


def test_mismatched_ca_key_is_rejected(ca, tmp_path):
    other = _make_ca(tmp_path, "other")

    with pytest.raises(X509Unavailable):
        load_ca(str(ca.cert_file), str(other.key_file), None)


def test_encrypted_ca_key_requires_the_password(tmp_path):
    test_ca = _make_ca(tmp_path, "encrypted", password="s3cret")

    loaded_cert, loaded_key = load_ca(
        str(test_ca.cert_file), str(test_ca.key_file), "s3cret"
    )
    assert loaded_cert.subject == test_ca.certificate.subject
    assert loaded_key.key_size == 256

    with pytest.raises(X509Unavailable):
        load_ca(str(test_ca.cert_file), str(test_ca.key_file), None)


def test_unsupported_ca_key_type_is_rejected(tmp_path):
    key = ed25519.Ed25519PrivateKey.generate()
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ed-ca")])
    created_at = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(created_at - timedelta(days=1))
        .not_valid_after(created_at + timedelta(days=3650))
        .add_extension(
            x509.BasicConstraints(ca=True, path_length=None), critical=True
        )
        .sign(key, None)
    )
    cert_file = tmp_path / "ed.crt"
    key_file = tmp_path / "ed.key"
    cert_file.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )

    with pytest.raises(X509Unavailable):
        load_ca(str(cert_file), str(key_file), None)


@pytest.mark.parametrize("column", ["serial", "subject_cn", "fingerprint_sha256"])
def test_serial_cn_and_fingerprint_are_unique(ca, db, column):
    tenant, device = _tenant_device(db)
    _, row = create_certificate(db, tenant.id, device.id)

    values = {
        "serial": "0" * 32,
        "subject_cn": "induhub-other",
        "fingerprint_sha256": "0" * 64,
    }
    values[column] = getattr(row, column)
    duplicate = DeviceCertificate(
        tenant_id=tenant.id,
        device_id=device.id,
        name="duplicate",
        not_before=row.not_before,
        not_after=row.not_after,
        status="active",
        created_at=datetime.now(UTC),
        **values,
    )
    db.add(duplicate)
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_create_retries_once_after_a_unique_collision(ca, db, monkeypatch):
    tenant, device = _tenant_device(db)
    first_issued, first_row = create_certificate(db, tenant.id, device.id)
    duplicate = IssuedCertificate(
        serial=first_row.serial,
        subject_cn=first_row.subject_cn,
        fingerprint_sha256=first_row.fingerprint_sha256,
        not_before=first_row.not_before,
        not_after=first_row.not_after,
        certificate_pem=first_issued.certificate_pem,
        private_key_pem=first_issued.private_key_pem,
    )
    real_issue = certificate_service.issue_certificate
    calls = {"count": 0}

    def fake_issue(*args, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            return duplicate
        return real_issue(*args, **kwargs)

    monkeypatch.setattr(certificate_service, "issue_certificate", fake_issue)

    issued, row = create_certificate(db, tenant.id, device.id)

    assert calls["count"] == 2
    assert row.serial == issued.serial
    assert row.serial != first_row.serial


def test_create_gives_up_after_two_collisions(ca, db, monkeypatch):
    tenant, device = _tenant_device(db)
    first_issued, first_row = create_certificate(db, tenant.id, device.id)
    duplicate = IssuedCertificate(
        serial=first_row.serial,
        subject_cn=first_row.subject_cn,
        fingerprint_sha256=first_row.fingerprint_sha256,
        not_before=first_row.not_before,
        not_after=first_row.not_after,
        certificate_pem=first_issued.certificate_pem,
        private_key_pem=first_issued.private_key_pem,
    )
    monkeypatch.setattr(
        certificate_service, "issue_certificate", lambda *a, **k: duplicate
    )

    with pytest.raises(AppError) as exc:
        create_certificate(db, tenant.id, device.id)

    assert exc.value.code == "CONFLICT_CERTIFICATE"
    assert exc.value.status_code == 409
    assert len(list_certificates(db, tenant.id, device.id)) == 1


def test_create_list_revoke_and_status(ca, db):
    tenant, device = _tenant_device(db)
    first_issued, first_row = create_certificate(
        db, tenant.id, device.id, name="primary", created_by=42
    )

    assert first_row.serial == first_issued.serial
    assert first_row.subject_cn == first_issued.subject_cn
    assert first_row.fingerprint_sha256 == first_issued.fingerprint_sha256
    assert first_row.not_before == first_issued.not_before
    assert first_row.not_after == first_issued.not_after
    assert first_row.name == "primary"
    assert first_row.status == "active"
    assert first_row.revoked_at is None
    assert first_row.created_by == 42
    assert certificate_status(first_row) == "active"

    _, second_row = create_certificate(
        db, tenant.id, device.id, name="secondary", validity_days=10
    )
    rows = list_certificates(db, tenant.id, device.id)
    assert [row.id for row in rows] == [second_row.id, first_row.id]

    revoked = revoke_certificate(
        db, tenant.id, device.id, first_row.id, reason="lost device"
    )
    assert revoked.status == "revoked"
    assert revoked.revoked_at is not None
    assert revoked.revoke_reason == "lost device"
    assert certificate_status(revoked) == "revoked"

    revoked_at = revoked.revoked_at
    repeated = revoke_certificate(
        db, tenant.id, device.id, first_row.id, reason="second call"
    )
    assert repeated.id == first_row.id
    assert repeated.revoked_at == revoked_at
    assert repeated.revoke_reason == "lost device"


def test_rotate_keeps_old_by_default_and_can_revoke_it(ca, db):
    tenant, device = _tenant_device(db)
    _, old = create_certificate(db, tenant.id, device.id, name="old")

    rotated_issued, new = rotate_certificate(
        db, tenant.id, device.id, old.id, name="new"
    )
    db.refresh(old)
    assert new.serial == rotated_issued.serial
    assert new.serial != old.serial
    assert new.name == "new"
    assert new.status == "active"
    assert old.status == "active"
    assert old.revoked_at is None
    assert certificate_status(old) == "active"

    _, old_revoked = create_certificate(
        db, tenant.id, device.id, name="second-old"
    )
    _, replacement = rotate_certificate(
        db, tenant.id, device.id, old_revoked.id, revoke_old=True
    )
    db.refresh(old_revoked)
    assert old_revoked.status == "revoked"
    assert old_revoked.revoked_at is not None
    assert old_revoked.revoke_reason == "rotated"
    assert replacement.status == "active"
    assert certificate_status(old_revoked) == "revoked"


def test_rotate_inherits_old_name_when_not_given(ca, db):
    tenant, device = _tenant_device(db)
    _, old = create_certificate(db, tenant.id, device.id, name="primary")

    _, new = rotate_certificate(db, tenant.id, device.id, old.id)

    assert new.name == "primary"


def test_rotate_collision_rolls_back_old_revocation(ca, db, monkeypatch):
    tenant, device = _tenant_device(db)
    _, old = create_certificate(db, tenant.id, device.id, name="old")
    first_issued, other = create_certificate(
        db, tenant.id, device.id, name="other"
    )
    duplicate = IssuedCertificate(
        serial=other.serial,
        subject_cn=other.subject_cn,
        fingerprint_sha256=other.fingerprint_sha256,
        not_before=other.not_before,
        not_after=other.not_after,
        certificate_pem=first_issued.certificate_pem,
        private_key_pem=first_issued.private_key_pem,
    )
    monkeypatch.setattr(
        certificate_service, "issue_certificate", lambda *a, **k: duplicate
    )

    with pytest.raises(AppError) as exc:
        rotate_certificate(
            db, tenant.id, device.id, old.id, revoke_old=True
        )

    assert exc.value.code == "CONFLICT_CERTIFICATE"
    db.refresh(old)
    assert old.status == "active"
    assert old.revoked_at is None
    # Only the original two certificates exist: the failed replacement was
    # rolled back and nothing new was persisted.
    assert len(list_certificates(db, tenant.id, device.id)) == 2


def test_create_certificate_rejects_unsafe_name(ca, db):
    tenant, device = _tenant_device(db)

    with pytest.raises(AppError) as exc:
        create_certificate(db, tenant.id, device.id, name="x" * 65)
    assert exc.value.code == "VALID_BAD_INPUT"

    with pytest.raises(AppError) as exc:
        create_certificate(db, tenant.id, device.id, name="   ")
    assert exc.value.code == "VALID_BAD_INPUT"


def test_revoke_reason_is_bounded(ca, db):
    tenant, device = _tenant_device(db)
    _, row = create_certificate(db, tenant.id, device.id)

    with pytest.raises(AppError) as exc:
        revoke_certificate(
            db, tenant.id, device.id, row.id, reason="x" * 256
        )

    assert exc.value.code == "VALID_BAD_INPUT"
    db.refresh(row)
    assert row.status == "active"


@pytest.mark.parametrize("days", [0, 3651])
def test_issue_certificate_rejects_out_of_bounds_validity(ca, days):
    with pytest.raises(AppError) as exc:
        issue_certificate(
            ca.certificate, ca.key, "default", "dev-1", "primary", days, now=NOW
        )

    assert exc.value.code == "VALID_BAD_INPUT"


def test_wrong_issuer_is_rejected(ca, tmp_path):
    other = _make_ca(tmp_path, "other-ca")
    issued = issue_certificate(
        ca.certificate, ca.key, "default", "dev-1", "primary", 30, now=NOW
    )
    leaf = _load(issued.certificate_pem)

    with pytest.raises(InvalidSignature):
        other.certificate.public_key().verify(
            leaf.signature,
            leaf.tbs_certificate_bytes,
            ec.ECDSA(leaf.signature_hash_algorithm),
        )


def test_tampered_leaf_is_rejected(ca):
    issued = issue_certificate(
        ca.certificate, ca.key, "default", "dev-1", "primary", 30, now=NOW
    )
    leaf = _load(issued.certificate_pem)
    tampered = bytearray(leaf.tbs_certificate_bytes)
    tampered[-1] ^= 0xFF

    with pytest.raises(InvalidSignature):
        ca.certificate.public_key().verify(
            leaf.signature,
            bytes(tampered),
            ec.ECDSA(leaf.signature_hash_algorithm),
        )


def test_nonexistent_ca_files_are_503(tmp_path):
    with pytest.raises(X509Unavailable):
        load_ca(
            str(tmp_path / "missing.crt"),
            str(tmp_path / "missing.key"),
            None,
        )


def test_malformed_ca_files_are_503(tmp_path):
    cert_file = tmp_path / "bad.crt"
    key_file = tmp_path / "bad.key"
    cert_file.write_text("not a certificate", encoding="utf-8")
    key_file.write_text("not a key", encoding="utf-8")

    with pytest.raises(X509Unavailable):
        load_ca(str(cert_file), str(key_file), None)


def test_default_validity_comes_from_settings(ca, db, monkeypatch):
    monkeypatch.setattr(settings, "cert_default_days", 7)
    tenant, device = _tenant_device(db)

    issued, _ = create_certificate(db, tenant.id, device.id)

    assert issued.not_after - issued.not_before == timedelta(days=7, minutes=5)


def test_certificate_status_derives_expiry_and_prefers_revocation(ca, db):
    tenant, device = _tenant_device(db)
    _, row = create_certificate(db, tenant.id, device.id)

    row.not_after = datetime.now(UTC) - timedelta(days=1)
    db.commit()
    assert certificate_status(row) == "expired"

    row.status = "revoked"
    row.revoked_at = datetime.now(UTC)
    db.commit()
    assert certificate_status(row) == "revoked"


def test_certificate_status_is_pending_before_not_before(ca, db):
    tenant, device = _tenant_device(db)
    _, row = create_certificate(db, tenant.id, device.id)
    row.not_before = datetime.now(UTC) + timedelta(hours=1)
    db.commit()

    assert certificate_status(row) == "pending"


def test_cross_tenant_access_is_not_found(ca, db):
    tenant_a, device_a = _tenant_device(db, "tenant-a")
    tenant_b, device_b = _tenant_device(db, "tenant-b")
    _, certificate_a = create_certificate(db, tenant_a.id, device_a.id)

    with pytest.raises(AppError) as exc:
        list_certificates(db, tenant_b.id, device_a.id)
    assert (exc.value.code, exc.value.status_code) == ("NOT_FOUND_DEVICE", 404)

    with pytest.raises(AppError) as exc:
        create_certificate(db, tenant_b.id, device_a.id)
    assert (exc.value.code, exc.value.status_code) == ("NOT_FOUND_DEVICE", 404)

    with pytest.raises(AppError) as exc:
        revoke_certificate(db, tenant_b.id, device_b.id, certificate_a.id)
    assert (exc.value.code, exc.value.status_code) == (
        "NOT_FOUND_CERTIFICATE",
        404,
    )

    with pytest.raises(AppError) as exc:
        rotate_certificate(db, tenant_b.id, device_b.id, certificate_a.id)
    assert (exc.value.code, exc.value.status_code) == (
        "NOT_FOUND_CERTIFICATE",
        404,
    )


def _alembic(db_url: str, revision: str, *, action: str = "upgrade") -> None:
    env = {**os.environ, "INDUHUB_DATABASE_URL": db_url}
    subprocess.run(
        [sys.executable, "-m", "alembic", action, revision],
        cwd=BACKEND,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _sqlite_schema(
    db_url: str, table: str
) -> tuple[dict[str, str], set[str], list[tuple[bool, tuple[str, ...]]], set]:
    engine = sa.create_engine(db_url)
    try:
        with engine.connect() as conn:
            columns = {
                row[1]: (row[2] or "").upper()
                for row in conn.execute(sa.text(f"PRAGMA table_info('{table}')"))
            }
            not_null = {
                row[1]
                for row in conn.execute(sa.text(f"PRAGMA table_info('{table}')"))
                if row[3]
            }
            indexes = []
            for row in conn.execute(sa.text(f"PRAGMA index_list('{table}')")):
                index_columns = tuple(
                    col[2]
                    for col in conn.execute(
                        sa.text(f"PRAGMA index_info('{row[1]}')")
                    )
                )
                indexes.append((bool(row[2]), index_columns))
            foreign_keys = {
                (row[3], row[2], row[4])
                for row in conn.execute(
                    sa.text(f"PRAGMA foreign_key_list('{table}')")
                )
            }
            return columns, not_null, indexes, foreign_keys
    finally:
        engine.dispose()


def _sqlite_tables(db_url: str) -> set[str]:
    engine = sa.create_engine(db_url)
    try:
        with engine.connect() as conn:
            return {
                row[0]
                for row in conn.execute(
                    sa.text("SELECT name FROM sqlite_master WHERE type='table'")
                )
            }
    finally:
        engine.dispose()


def test_migration_0012_schema_and_round_trip(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'p2a.db'}"
    _alembic(db_url, REVISION)

    columns, not_null, indexes, foreign_keys = _sqlite_schema(
        db_url, "device_certificate"
    )
    assert set(columns) == {
        "id",
        "tenant_id",
        "device_id",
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
        "created_by",
    }
    assert columns["name"] == "VARCHAR(64)"
    assert columns["serial"] == "VARCHAR(64)"
    assert columns["subject_cn"] == "VARCHAR(64)"
    assert columns["fingerprint_sha256"] == "VARCHAR(64)"
    assert columns["status"] == "VARCHAR(16)"
    assert columns["revoke_reason"] == "VARCHAR(255)"
    assert not_null == {
        "id",
        "tenant_id",
        "device_id",
        "name",
        "serial",
        "subject_cn",
        "fingerprint_sha256",
        "not_before",
        "not_after",
        "status",
        "created_at",
    }

    assert (True, ("serial",)) in indexes
    assert (True, ("subject_cn",)) in indexes
    assert (True, ("fingerprint_sha256",)) in indexes
    assert (False, ("tenant_id",)) in indexes
    assert (False, ("device_id",)) in indexes
    assert (False, ("tenant_id", "device_id")) in indexes
    assert ("tenant_id", "tenant", "id") in foreign_keys
    assert ("device_id", "device", "id") in foreign_keys

    _alembic(db_url, PREVIOUS, action="downgrade")
    assert "device_certificate" not in _sqlite_tables(db_url)
    assert {"tenant", "device"} <= _sqlite_tables(db_url)

    _alembic(db_url, REVISION)
    assert "device_certificate" in _sqlite_tables(db_url)
