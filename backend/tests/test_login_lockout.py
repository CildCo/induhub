from datetime import UTC, datetime, timedelta

from induhub.modules.audit.models import AuditEvent
from induhub.modules.iam.models import User
from induhub.modules.iam.service import authenticate
from induhub.modules.tenant.models import Tenant


def _login(client, password, username="admin"):
    return client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )


def test_five_failures_lock_account(client, admin):
    for _ in range(5):
        response = _login(client, "wrong")
        assert response.status_code == 401
        assert response.json()["code"] == "AUTH_INVALID_CREDENTIALS"

    response = _login(client, "admin123")
    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_LOCKED"


def test_locked_account_rejects_wrong_password_with_locked_code(client, admin):
    for _ in range(5):
        _login(client, "wrong")

    response = _login(client, "wrong")
    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_LOCKED"


def test_expired_lock_allows_login_and_resets_counters(client, admin, db):
    # SQLite returns naive datetimes, so store a naive UTC instant to exercise
    # the same comparison path as a value loaded from the database.
    admin.locked_until = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=1)
    admin.failed_login_count = 4
    db.commit()

    response = _login(client, "admin123")
    assert response.status_code == 200

    db.refresh(admin)
    assert admin.failed_login_count == 0
    assert admin.locked_until is None


def test_success_before_threshold_resets_counter(client, admin, db):
    for _ in range(4):
        assert _login(client, "wrong").status_code == 401

    assert _login(client, "admin123").status_code == 200

    db.refresh(admin)
    assert admin.failed_login_count == 0
    assert admin.locked_until is None


def test_disabled_tenant_login_is_rejected(client, admin, db):
    tenant = db.get(Tenant, admin.tenant_id)
    tenant.status = "disabled"
    db.commit()

    response = _login(client, "admin123")
    assert response.status_code == 403
    assert response.json()["code"] == "TENANT_DISABLED"


def test_unknown_user_keeps_generic_invalid_credentials(client, admin):
    response = _login(client, "admin123", username="nobody")
    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_INVALID_CREDENTIALS"


def test_failed_attempt_persists_from_fresh_session(client, admin, session_factory):
    assert _login(client, "wrong").status_code == 401

    with session_factory() as fresh:
        assert fresh.get(User, admin.id).failed_login_count == 1


def test_failures_from_separate_sessions_accumulate(admin, session_factory):
    with session_factory() as first:
        assert authenticate(first, "admin", "wrong") is None
    with session_factory() as second:
        assert authenticate(second, "admin", "wrong") is None

    with session_factory() as fresh:
        assert fresh.get(User, admin.id).failed_login_count == 2


def test_fifth_failure_locks_and_resets_counter(client, admin, session_factory):
    for _ in range(5):
        assert _login(client, "wrong").status_code == 401

    with session_factory() as fresh:
        user = fresh.get(User, admin.id)
        assert user.failed_login_count == 0
        locked_until = user.locked_until
        assert locked_until is not None
        if locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=UTC)
        assert locked_until > datetime.now(UTC)


def test_failed_and_locked_attempts_are_audited(client, admin, db):
    for _ in range(5):
        _login(client, "wrong")

    failed = (
        db.query(AuditEvent)
        .filter(AuditEvent.user_id == admin.id, AuditEvent.action == "AUTH_LOGIN_FAILED")
        .all()
    )
    locked = (
        db.query(AuditEvent)
        .filter(AuditEvent.user_id == admin.id, AuditEvent.action == "AUTH_LOCKED")
        .all()
    )

    assert len(failed) == 5
    assert len(locked) == 1
    assert all(event.result == "failure" for event in failed + locked)
