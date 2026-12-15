"""CA loading and device certificate signing.

The CA private key is only ever held in memory by these functions.  Device
private keys are generated here, returned once in :class:`IssuedCertificate`
and never persisted.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal, Protocol

from cryptography import x509
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from induhub.core.errors import AppError

CAKey = rsa.RSAPrivateKey | ec.EllipticCurvePrivateKey
CAPublicKey = rsa.RSAPublicKey | ec.EllipticCurvePublicKey
CertificateStatus = Literal["active", "revoked", "expired", "pending"]

MIN_VALIDITY_DAYS = 1
MAX_VALIDITY_DAYS = 3650

_DNS_LABEL = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")


class X509Unavailable(AppError):
    """Raised when the operator-provided CA cannot sign certificates."""

    def __init__(self, message: str = "证书签发未配置") -> None:
        super().__init__("X509_UNAVAILABLE", message, status_code=503)


@dataclass(frozen=True)
class IssuedCertificate:
    """A freshly signed certificate and its one-time private key."""

    serial: str
    subject_cn: str
    fingerprint_sha256: str
    not_before: datetime
    not_after: datetime
    certificate_pem: str
    private_key_pem: str = field(repr=False)


class _CertificateRow(Protocol):
    status: str
    revoked_at: datetime | None
    not_before: datetime
    not_after: datetime


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _public_key_der(key: CAPublicKey) -> bytes:
    return key.public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def _validate_ca_certificate(
    ca_cert: x509.Certificate, now: datetime | None = None
) -> None:
    """Reject a CA that cannot issue currently usable leaf certificates.

    The CA must be a CA certificate, must be inside its validity window, and,
    when it carries a KeyUsage extension, must permit certificate signing.
    """
    try:
        basic = ca_cert.extensions.get_extension_for_class(x509.BasicConstraints)
    except x509.ExtensionNotFound as exc:
        raise X509Unavailable() from exc
    if not basic.value.ca:
        raise X509Unavailable()

    try:
        usage = ca_cert.extensions.get_extension_for_class(x509.KeyUsage)
    except x509.ExtensionNotFound:
        pass
    else:
        if not usage.value.key_cert_sign:
            raise X509Unavailable()

    current = _as_utc(now) if now is not None else datetime.now(UTC)
    if _as_utc(ca_cert.not_valid_before_utc) > current:
        raise X509Unavailable()
    if _as_utc(ca_cert.not_valid_after_utc) < current:
        raise X509Unavailable()


def load_ca_certificate(
    cert_file: str | None, now: datetime | None = None
) -> x509.Certificate:
    """Load and validate the public CA certificate without its private key.

    Used by ``GET /x509/ca``: the endpoint must serve the public certificate
    even when the signing key is unavailable or not mounted on that replica.
    """
    if not cert_file:
        raise X509Unavailable()
    try:
        cert_bytes = Path(cert_file).read_bytes()
    except OSError as exc:
        raise X509Unavailable() from exc
    try:
        ca_cert = x509.load_pem_x509_certificate(cert_bytes)
    except (ValueError, UnsupportedAlgorithm) as exc:
        raise X509Unavailable() from exc
    _validate_ca_certificate(ca_cert, now)
    return ca_cert


def load_ca(
    cert_file: str | None,
    key_file: str | None,
    password: str | None,
) -> tuple[x509.Certificate, CAKey]:
    """Load and validate an operator CA certificate and private key.

    Raises :class:`X509Unavailable` (HTTP 503) when the files are missing,
    unreadable, outside their validity window, not a CA certificate, a CA
    whose KeyUsage forbids certificate signing, use an unsupported key type,
    or the key does not match the certificate.
    """
    if not cert_file or not key_file:
        raise X509Unavailable()
    ca_cert = load_ca_certificate(cert_file)
    try:
        key_bytes = Path(key_file).read_bytes()
    except OSError as exc:
        raise X509Unavailable() from exc

    try:
        ca_key = serialization.load_pem_private_key(
            key_bytes,
            password=password.encode("utf-8") if password else None,
        )
    except (ValueError, TypeError, UnsupportedAlgorithm) as exc:
        raise X509Unavailable() from exc

    if not isinstance(ca_key, (rsa.RSAPrivateKey, ec.EllipticCurvePrivateKey)):
        raise X509Unavailable()
    try:
        cert_der = _public_key_der(ca_cert.public_key())
        key_der = _public_key_der(ca_key.public_key())
    except (TypeError, ValueError) as exc:
        raise X509Unavailable() from exc
    if cert_der != key_der:
        raise X509Unavailable()
    return ca_cert, ca_key


def _new_serial_hex() -> str:
    while True:
        serial_hex = secrets.token_hex(16)
        if int(serial_hex, 16) != 0:
            return serial_hex


def _is_dns_label(value: str) -> bool:
    return bool(_DNS_LABEL.fullmatch(value))


def issue_certificate(
    ca_cert: x509.Certificate,
    ca_key: CAKey,
    tenant_code: str,
    device_code: str,
    name: str,
    days: int,
    now: datetime | None = None,
) -> IssuedCertificate:
    """Sign a client certificate for a device.

    ``tenant_code`` and ``name`` are accepted for call-site symmetry and
    audit context; the certificate identity is ``induhub-<serial>``.
    """
    # Defense in depth: the API schema and service also bound the validity,
    # but the signer must never mint a certificate outside the permitted
    # window if called directly.
    if days < MIN_VALIDITY_DAYS or days > MAX_VALIDITY_DAYS:
        raise AppError(
            "VALID_BAD_INPUT",
            f"有效期天数必须在 {MIN_VALIDITY_DAYS} 到 {MAX_VALIDITY_DAYS} 之间",
            status_code=400,
            details={"validity_days": days},
        )
    issued_at = _as_utc(now) if now is not None else datetime.now(UTC)
    not_before = issued_at - timedelta(minutes=5)
    not_after = issued_at + timedelta(days=days)

    # The leaf may never outlive its issuer. A backdated ``not_before`` is
    # also outside the CA window when the CA itself is not yet valid. A CA
    # created moments ago (not_before within the 5-minute skew) is clamped so
    # issuance is not blocked until the skew elapses.
    ca_not_before = _as_utc(ca_cert.not_valid_before_utc)
    ca_not_after = _as_utc(ca_cert.not_valid_after_utc)
    if ca_not_before > issued_at:
        raise AppError(
            "VALID_CERTIFICATE_LIFETIME",
            "CA 尚未生效, 无法签发证书",
            status_code=422,
            details={"ca_not_before": ca_not_before.isoformat()},
        )
    if not_before < ca_not_before:
        not_before = ca_not_before
    if not_after > ca_not_after:
        raise AppError(
            "VALID_CERTIFICATE_LIFETIME",
            "证书有效期超出 CA 有效期",
            status_code=422,
            details={
                "requested_not_before": not_before.isoformat(),
                "requested_not_after": not_after.isoformat(),
                "ca_not_before": ca_not_before.isoformat(),
                "ca_not_after": ca_not_after.isoformat(),
            },
        )
    serial_hex = _new_serial_hex()
    subject_cn = f"induhub-{serial_hex}"

    private_key = ec.generate_private_key(ec.SECP256R1())
    builder = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, subject_cn)]))
        .issuer_name(ca_cert.subject)
        .public_key(private_key.public_key())
        .serial_number(int(serial_hex, 16))
        .not_valid_before(not_before)
        .not_valid_after(not_after)
        .add_extension(
            x509.BasicConstraints(ca=False, path_length=None), critical=True
        )
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]),
            critical=False,
        )
    )
    if _is_dns_label(device_code):
        builder = builder.add_extension(
            x509.SubjectAlternativeName([x509.DNSName(device_code)]),
            critical=False,
        )

    certificate = builder.sign(ca_key, hashes.SHA256())
    certificate_pem = certificate.public_bytes(serialization.Encoding.PEM).decode("ascii")
    private_key_pem = private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode("ascii")
    return IssuedCertificate(
        serial=serial_hex,
        subject_cn=subject_cn,
        fingerprint_sha256=fingerprint_sha256(certificate_pem),
        not_before=not_before,
        not_after=not_after,
        certificate_pem=certificate_pem,
        private_key_pem=private_key_pem,
    )


def fingerprint_sha256(cert_pem: str) -> str:
    """Return the lowercase hex SHA-256 fingerprint of a PEM certificate."""
    certificate = x509.load_pem_x509_certificate(cert_pem.encode("ascii"))
    der = certificate.public_bytes(serialization.Encoding.DER)
    return hashlib.sha256(der).hexdigest()


def certificate_status(row: _CertificateRow, now: datetime | None = None) -> CertificateStatus:
    """Derive status: revocation wins, then not-yet-valid, then expiry.

    ``pending`` means ``not_before`` is still in the future; it is treated as
    "not active" everywhere (including MQTT auth) so a certificate can never
    be used before its validity window.
    """
    if row.status == "revoked" or row.revoked_at is not None:
        return "revoked"
    current = _as_utc(now) if now is not None else datetime.now(UTC)
    if _as_utc(row.not_before) > current:
        return "pending"
    if _as_utc(row.not_after) <= current:
        return "expired"
    return "active"
