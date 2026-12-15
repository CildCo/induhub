"""Seed a development database with a default tenant and administrator.

Run from the backend directory, for example::

    .venv/Scripts/python ../scripts/dev_seed.py
    .venv/Scripts/python ../scripts/dev_seed.py \
        --platform-username root --platform-password 'change-me'

The default tenant admin password is read from ``INDUHUB_ADMIN_PASSWORD``.
Nothing destructive happens at import time; call :func:`main` (or execute the
script) to create tables and rows.
"""

from __future__ import annotations

import argparse
import os

import induhub.models  # noqa: F401
from induhub.core.db import Base, SessionLocal, engine
from induhub.core.security import hash_password
from induhub.modules.iam.models import Role, User, UserRole
from induhub.modules.tenant.models import Tenant

DEFAULT_TENANT_CODE = "default"
DEFAULT_TENANT_NAME = "Default"
DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_ADMIN_PASSWORD = "admin123"
PLATFORM_ADMIN_ROLE = "platform_admin"


def ensure_default_tenant(db) -> Tenant:
    """Return the default tenant, creating it when it is missing."""
    tenant = db.query(Tenant).filter_by(code=DEFAULT_TENANT_CODE).first()
    if tenant is None:
        tenant = Tenant(code=DEFAULT_TENANT_CODE, name=DEFAULT_TENANT_NAME)
        db.add(tenant)
        db.flush()
    return tenant


def ensure_tenant_admin(db, tenant: Tenant, password: str) -> User:
    """Create the default tenant's ``admin`` user and role when missing."""
    user = db.query(User).filter_by(username=DEFAULT_ADMIN_USERNAME).first()
    if user is not None:
        print("admin already exists")
        return user

    role = db.query(Role).filter_by(tenant_id=tenant.id, code="admin").first()
    if role is None:
        role = Role(
            tenant_id=tenant.id,
            code="admin",
            name="Admin",
            permissions=["*"],
        )
        db.add(role)
        db.flush()

    user = User(
        tenant_id=tenant.id,
        username=DEFAULT_ADMIN_USERNAME,
        password_hash=hash_password(password),
        status="active",
    )
    db.add(user)
    db.flush()
    db.add(
        UserRole(
            tenant_id=tenant.id,
            user_id=user.id,
            role_id=role.id,
            scope_type="tenant",
            scope_id=tenant.id,
        )
    )
    db.commit()
    print("seeded admin")
    return user


def ensure_platform_admin(db, username: str, password: str) -> User:
    """Create a tenantless platform administrator when missing."""
    user = db.query(User).filter_by(username=username).first()
    if user is not None:
        print(f"platform user {username} already exists")
        return user

    role = db.query(Role).filter_by(tenant_id=None, code=PLATFORM_ADMIN_ROLE).first()
    if role is None:
        role = Role(
            tenant_id=None,
            code=PLATFORM_ADMIN_ROLE,
            name="Platform Admin",
            permissions=["*"],
        )
        db.add(role)
        db.flush()

    user = User(
        tenant_id=None,
        username=username,
        password_hash=hash_password(password),
        status="active",
    )
    db.add(user)
    db.flush()
    db.add(
        UserRole(
            tenant_id=None,
            user_id=user.id,
            role_id=role.id,
            scope_type="platform",
            scope_id=None,
        )
    )
    db.commit()
    print(f"seeded platform admin {username}")
    return user


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--platform-username",
        help="create a tenantless platform administrator with this username",
    )
    parser.add_argument(
        "--platform-password",
        help="password for the platform administrator (never printed)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if bool(args.platform_username) != bool(args.platform_password):
        parser.error(
            "--platform-username and --platform-password must be provided together"
        )

    admin_password = os.environ.get("INDUHUB_ADMIN_PASSWORD", DEFAULT_ADMIN_PASSWORD)
    if admin_password == DEFAULT_ADMIN_PASSWORD:
        print(
            "warning: using the development administrator password; "
            "set INDUHUB_ADMIN_PASSWORD before exposing the platform"
        )

    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        tenant = ensure_default_tenant(db)
        ensure_tenant_admin(db, tenant, admin_password)
        if args.platform_username:
            ensure_platform_admin(
                db, args.platform_username, args.platform_password
            )
        db.commit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
