#!/usr/bin/env python3
"""Create a local Ed25519 OTA signing key for development.

The API signs OTA package digests with an operator-provided Ed25519 key. For
local development and browser tests, this helper writes an unencrypted PKCS#8
PEM private key to ``.work/dev-ota/signing.key``. It only prints the path; key
material is never printed or logged.

Point the backend at the generated file before starting it::

    INDUHUB_OTA_SIGNING_KEY_FILE=.work/dev-ota/signing.key

The private key is created with mode 0600 on POSIX systems; Windows
filesystems do not enforce POSIX modes, so treat the file as sensitive there
too. The directory is ignored by git. Do not use this key outside local
development.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

DEFAULT_PATH = Path(__file__).resolve().parents[1] / ".work" / "dev-ota" / "signing.key"


def _write_private_key(path: Path, data: bytes) -> None:
    """Write the key through a 0600 temp file and atomically replace the target."""
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(
        tmp_path,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
        0o600,
    )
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


def create_key(path: Path, *, force: bool = False) -> Path:
    """Create an Ed25519 private key PEM at ``path``.

    Refuses to replace an existing file unless ``force`` is true, so an
    accidentally repeated invocation cannot invalidate already-signed
    packages.
    """
    if path.exists() and not force:
        raise SystemExit(
            f"refusing to overwrite existing signing key: {path} "
            "(pass --force to replace it)"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    key = ed25519.Ed25519PrivateKey.generate()
    data = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    _write_private_key(path, data)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--path",
        type=Path,
        default=DEFAULT_PATH,
        help="signing key path (default: .work/dev-ota/signing.key)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="replace an existing signing key",
    )
    args = parser.parse_args()
    print(create_key(args.path.resolve(), force=args.force))


if __name__ == "__main__":
    main()
