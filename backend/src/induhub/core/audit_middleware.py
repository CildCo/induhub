import logging
from collections.abc import Mapping

from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from induhub.core.db import SessionLocal
from induhub.core.errors import AppError
from induhub.core.principal import principal_from_api_key
from induhub.core.security import decode_access_token
from induhub.modules.audit.service import record_audit

logger = logging.getLogger(__name__)


def audit_identity(db: Session, headers: Mapping[str, str]) -> tuple[int | None, int | None]:
    """Best-effort identity attribution for audit events.

    Precedence matches ``get_principal``: a present ``X-API-Key`` is the
    authorized identity, even when a Bearer token is also sent. Missing or
    invalid credentials are recorded anonymously instead of failing the
    response that has already been produced.
    """
    api_key = headers.get("X-API-Key")
    if api_key:
        try:
            principal = principal_from_api_key(db, api_key)
        except (ValueError, AppError):
            return None, None
        # An API key is its own principal and has no user identity.
        return principal.tenant_id, None

    authorization = headers.get("Authorization", "")
    if authorization.startswith("Bearer "):
        try:
            payload = decode_access_token(
                authorization.removeprefix("Bearer ").strip()
            )
        except ValueError:
            return None, None
        return payload.tenant_id, payload.user_id
    return None, None


class AuditMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        if request.method in {"GET", "HEAD", "OPTIONS"}:
            return response
        if response.status_code >= 500:
            return response
        with SessionLocal() as db:
            try:
                tenant_id, user_id = audit_identity(db, request.headers)
            except Exception:
                # Attribution is best-effort; a lookup failure must not turn a
                # successful response into an error.
                logger.exception("audit identity lookup failed")
                db.rollback()
                tenant_id, user_id = None, None
            record_audit(
                db,
                tenant_id=tenant_id,
                user_id=user_id,
                action=f"{request.method} {request.url.path}",
                ip=request.client.host if request.client else None,
                trace_id=getattr(request.state, "trace_id", None),
                result="success" if response.status_code < 400 else "failure",
            )
        return response
