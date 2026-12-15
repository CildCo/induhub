import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

os.environ.setdefault("INDUHUB_CONFIG_KEY", "test-config-key")

import induhub.models  # noqa: F401
from induhub.core.db import Base, get_db
from induhub.core.security import create_access_token, hash_password
from induhub.main import app
from induhub.modules.iam.models import Role, User, UserRole
from induhub.modules.tenant.models import Tenant


@pytest.fixture
def session_factory(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture
def db(session_factory):
    session = session_factory()
    yield session
    session.close()


@pytest.fixture
def client(db):
    def override():
        yield db

    app.dependency_overrides[get_db] = override
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def audit_session_factory(session_factory):
    import induhub.core.audit_middleware as audit_middleware

    audit_middleware.SessionLocal = session_factory
    yield


@pytest.fixture
def admin(db):
    tenant = Tenant(code="default", name="Default")
    db.add(tenant)
    db.flush()
    role = Role(
        tenant_id=tenant.id,
        code="admin",
        name="Admin",
        permissions=["*"],
    )
    user = User(
        tenant_id=tenant.id,
        username="admin",
        email="admin@example.com",
        password_hash=hash_password("admin123"),
        status="active",
    )
    db.add_all([role, user])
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
    return user


@pytest.fixture
def auth_headers(admin):
    return {"Authorization": f"Bearer {create_access_token(admin.id, admin.tenant_id)}"}
