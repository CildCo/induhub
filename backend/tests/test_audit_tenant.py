def _platform_headers(db):
    from induhub.core.security import create_access_token
    from induhub.modules.iam.models import Role, User, UserRole

    user = User(
        tenant_id=None, username="platform", password_hash="hash", status="active"
    )
    db.add(user)
    db.flush()
    role = Role(
        tenant_id=None, code="platform_admin", name="Platform", permissions=["*"]
    )
    db.add(role)
    db.flush()
    db.add(
        UserRole(
            tenant_id=None,
            user_id=user.id,
            role_id=role.id,
            scope_type="platform",
        )
    )
    db.commit()
    return {"Authorization": f"Bearer {create_access_token(user.id, None)}"}


def _create_other_tenant(db):
    from induhub.modules.tenant.schemas import TenantCreate
    from induhub.modules.tenant.service import create_tenant

    return create_tenant(
        db,
        TenantCreate(
            code="T8",
            name="T8",
            admin_username="t8admin",
            admin_password="t8admin123",
        ),
    )


def _create_other_tenant_event(db):
    from induhub.modules.audit.models import AuditEvent

    other = _create_other_tenant(db)
    db.add(AuditEvent(tenant_id=other.id, action="OTHER", result="success"))
    db.commit()
    return other


def test_audit_is_tenant_scoped(client, db, admin, auth_headers):
    other = _create_other_tenant_event(db)

    response = client.get("/api/v1/audit-events", headers=auth_headers)

    assert response.status_code == 200
    assert all(item["tenant_id"] != other.id for item in response.json()["items"])


def test_platform_admin_sees_other_tenant_event(client, db):
    other = _create_other_tenant_event(db)
    headers = _platform_headers(db)

    response = client.get("/api/v1/platform/audit-events", headers=headers)

    assert response.status_code == 200
    assert any(item["tenant_id"] == other.id for item in response.json()["items"])

    filtered = client.get(
        f"/api/v1/platform/audit-events?tenant_id={other.id}", headers=headers
    )
    assert filtered.status_code == 200
    assert {item["tenant_id"] for item in filtered.json()["items"]} == {other.id}


def test_tenant_user_cannot_read_platform_audit(client, db, auth_headers):
    _create_other_tenant_event(db)

    response = client.get("/api/v1/platform/audit-events", headers=auth_headers)

    assert response.status_code == 403


def test_api_key_write_is_audited_with_key_tenant(client, db, admin, auth_headers):
    from induhub.modules.audit.models import AuditEvent

    created = client.post(
        "/api/v1/api-keys",
        headers=auth_headers,
        json={"name": "audit-writer", "scopes": ["iam.user.write"]},
    )
    assert created.status_code == 201, created.text

    response = client.post(
        "/api/v1/users",
        headers={"X-API-Key": created.json()["key"]},
        json={"username": "keymade", "password": "keymade123"},
    )
    assert response.status_code == 201, response.text

    db.expire_all()
    event = (
        db.query(AuditEvent)
        .filter(
            AuditEvent.action == "POST /api/v1/users",
            AuditEvent.user_id.is_(None),
        )
        .one()
    )
    assert event.tenant_id == admin.tenant_id


def test_api_key_identity_takes_precedence_over_bearer(client, db, admin, auth_headers):
    from induhub.core.security import create_access_token
    from induhub.modules.audit.models import AuditEvent
    from induhub.modules.iam.models import User

    other = _create_other_tenant(db)
    other_admin = db.query(User).filter(User.username == "t8admin").one()
    other_headers = {
        "Authorization": f"Bearer {create_access_token(other_admin.id, other.id)}"
    }
    created = client.post(
        "/api/v1/api-keys",
        headers=other_headers,
        json={"name": "other-writer", "scopes": ["iam.user.write"]},
    )
    assert created.status_code == 201, created.text

    response = client.post(
        "/api/v1/users",
        headers={**auth_headers, "X-API-Key": created.json()["key"]},
        json={"username": "combined", "password": "combined123"},
    )
    assert response.status_code == 201, response.text

    db.expire_all()
    event = (
        db.query(AuditEvent)
        .filter(
            AuditEvent.action == "POST /api/v1/users",
            AuditEvent.user_id.is_(None),
        )
        .one()
    )
    assert event.tenant_id == other.id
    assert event.tenant_id != admin.tenant_id


def test_invalid_bearer_does_not_hide_api_key_write(client, db, admin, auth_headers):
    from induhub.modules.audit.models import AuditEvent

    created = client.post(
        "/api/v1/api-keys",
        headers=auth_headers,
        json={"name": "key-writer", "scopes": ["iam.user.write"]},
    )
    assert created.status_code == 201, created.text

    response = client.post(
        "/api/v1/users",
        headers={
            "Authorization": "Bearer not-a-valid-token",
            "X-API-Key": created.json()["key"],
        },
        json={"username": "keyonly", "password": "keyonly123"},
    )
    assert response.status_code == 201, response.text

    db.expire_all()
    event = (
        db.query(AuditEvent)
        .filter(
            AuditEvent.action == "POST /api/v1/users",
            AuditEvent.user_id.is_(None),
        )
        .one()
    )
    assert event.tenant_id == admin.tenant_id


def test_identity_lookup_failure_returns_normal_response(
    client, db, admin, auth_headers, monkeypatch, caplog
):
    import induhub.core.audit_middleware as audit_middleware
    from induhub.modules.audit.models import AuditEvent

    def failing_identity(db, headers):
        raise RuntimeError("identity lookup failed")

    monkeypatch.setattr(audit_middleware, "audit_identity", failing_identity)

    response = client.post(
        "/api/v1/users",
        headers=auth_headers,
        json={"username": "resilient", "password": "resilient123"},
    )
    assert response.status_code == 201, response.text

    db.expire_all()
    event = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "POST /api/v1/users")
        .one()
    )
    assert event.tenant_id is None
    assert event.user_id is None
    assert "audit identity lookup failed" in caplog.text


def test_missing_identity_does_not_break_successful_write(client, db, admin):
    from induhub.modules.audit.models import AuditEvent

    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "admin123"},
    )
    assert response.status_code == 200

    db.expire_all()
    event = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "POST /api/v1/auth/login")
        .one()
    )
    assert event.tenant_id is None
    assert event.user_id is None
    assert event.result == "success"


def test_invalid_identity_is_recorded_anonymously(client, db):
    from induhub.modules.audit.models import AuditEvent

    response = client.post(
        "/api/v1/users",
        headers={"Authorization": "Bearer invalid-token"},
        json={"username": "nobody", "password": "nobody123"},
    )
    assert response.status_code == 401

    db.expire_all()
    event = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "POST /api/v1/users")
        .one()
    )
    assert event.tenant_id is None
    assert event.user_id is None
    assert event.result == "failure"
