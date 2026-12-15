#!/usr/bin/env python3
"""Create a local development CA for the device certificate flow.

The API signs device certificates with an operator-provided CA. For local
development and browser tests, this helper writes a self-signed ECDSA P-256
CA to ``.work/dev-ca/ca.crt`` and ``.work/dev-ca/ca.key`` when the pair does
not already exist. It only prints the two paths; key material is never
printed or logged.

Point the backend at the generated files before starting it::

    INDUHUB_CA_CERT_FILE=.work/dev-ca/ca.crt
    INDUHUB_CA_KEY_FILE=.work/dev-ca/ca.key

The private key is created with mode 0600 on POSIX systems; Windows
filesystems do not enforce POSIX modes, so treat the file as sensitive there
too. The directory is ignored by git. Do not use this CA outside local
development.
"""

from __future__ import annotations

import argparse
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

DEFAULT_DIR = Path(__file__).resolve().parents[1] / ".work" / "dev-ca"
CA_COMMON_NAME = "InduHub Development CA"
CA_VALID_DAYS = 3650


def _write_private_key(path: Path, data: bytes) -> None:
    """Write the key through a 0600 temp file and atomically replace the target."""
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


def create_ca(directory: Path) -> tuple[Path, Path]:
    cert_path = directory / "ca.crt"
    key_path = directory / "ca.key"
    cert_exists = cert_path.is_file()
    key_exists = key_path.is_file()
    if cert_exists and key_exists:
        return cert_path, key_path
    if cert_exists or key_exists:
        # Never overwrite half a pair: the existing key/cert may still be in
        # use, and regenerating only one side would silently invalidate it.
        raise SystemExit(
            "refusing to overwrite a partial CA pair; both or neither of "
            f"{cert_path} and {key_path} must exist"
        )

    directory.mkdir(parents=True, exist_ok=True)

    key = ec.generate_private_key(ec.SECP256R1())
    subject = issuer = x509.Name(
        [x509.NameAttribute(NameOID.COMMON_NAME, CA_COMMON_NAME)]
    )
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=CA_VALID_DAYS))
        .add_extension(
            x509.BasicConstraints(ca=True, path_length=0), critical=True
        )
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(key.public_key()),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )

    key_bytes = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    _write_private_key(key_path, key_bytes)
    cert_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    return cert_path, key_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dir",
        type=Path,
        default=DEFAULT_DIR,
        help="directory for ca.crt and ca.key (default: .work/dev-ca)",
    )
    args = parser.parse_args()
    cert_path, key_path = create_ca(args.dir.resolve())
    print(cert_path)
    print(key_path)


if __name__ == "__main__":
    main()
