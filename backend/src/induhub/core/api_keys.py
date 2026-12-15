import hashlib
import secrets

API_KEY_MARKER = "oi_"


def generate_api_key() -> tuple[str, str, str]:
    """Return ``(raw, prefix, sha256_hash)`` for a new API key."""
    prefix = secrets.token_hex(4)
    secret = secrets.token_urlsafe(32)
    raw = f"{API_KEY_MARKER}{prefix}_{secret}"
    return raw, prefix, hash_api_key(raw)


def hash_api_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def extract_prefix(raw: str) -> str:
    """Extract the lookup prefix without trusting the rest of the key."""
    if not raw.startswith(API_KEY_MARKER):
        return ""
    parts = raw.split("_", 2)
    return parts[1] if len(parts) == 3 else ""
