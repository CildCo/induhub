"""Ed25519 signing of OTA package digests.

Signatures are computed over the **raw 32-byte SHA-256 digest**, not its
hex encoding.  Devices must verify against the same raw digest (see
``OtaStorage.sha256_digest``).

The private key is loaded from an operator-provided file and kept only in
memory.  It is never stored in the database, returned from an API, or logged;
:class:`SigningKey` excludes the key object from its repr.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from induhub.core.errors import AppError

UNAVAILABLE_MESSAGE = "OTA 签名未配置"


@dataclass(frozen=True)
class SigningKey:
    """An Ed25519 private key and its PEM-encoded public key."""

    private_key: ed25519.Ed25519PrivateKey = field(repr=False)
    public_pem: str


def _unavailable() -> AppError:
    return AppError("OTA_SIGNING_UNAVAILABLE", UNAVAILABLE_MESSAGE, status_code=503)


def load_signing_key(path: str | Path | None) -> SigningKey:
    """Load the operator's Ed25519 signing key from ``path``.

    Missing, unreadable, malformed, encrypted, or non-Ed25519 keys all raise
    the same 503 so callers cannot distinguish key state from a response.
    """
    if not path:
        raise _unavailable()
    try:
        data = Path(path).read_bytes()
        key = serialization.load_pem_private_key(data, password=None)
    except (OSError, ValueError, TypeError, UnsupportedAlgorithm) as exc:
        raise _unavailable() from exc
    if not isinstance(key, ed25519.Ed25519PrivateKey):
        raise _unavailable()
    public_pem = (
        key.public_key()
        .public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("ascii")
    )
    return SigningKey(private_key=key, public_pem=public_pem)


def sign_digest(key: SigningKey, digest: bytes) -> str:
    """Sign a raw 32-byte SHA-256 digest and return the lowercase hex signature.

    ``digest`` must be the 32 raw digest bytes; signing the 64-character hex
    string (or any other length) is rejected as a programming error.
    """
    if not isinstance(digest, (bytes, bytearray)) or len(digest) != 32:
        raise ValueError("digest must be exactly 32 raw SHA-256 bytes")
    return key.private_key.sign(bytes(digest)).hex()


def verify_signature(public_pem: str, digest: bytes, signature_hex: str) -> bool:
    """Verify a hex signature over a raw 32-byte digest.

    Malformed input, including a digest that is not exactly 32 bytes, is
    rejected with ``False`` rather than raising.
    """
    if not isinstance(digest, (bytes, bytearray)) or len(digest) != 32:
        return False
    try:
        public_key = serialization.load_pem_public_key(public_pem.encode("ascii"))
        signature = bytes.fromhex(signature_hex)
    except (ValueError, TypeError, UnsupportedAlgorithm):
        return False
    if not isinstance(public_key, ed25519.Ed25519PublicKey):
        return False
    try:
        public_key.verify(signature, bytes(digest))
    except (InvalidSignature, ValueError):
        return False
    return True
