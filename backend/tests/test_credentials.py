"""Credential metadata, expiry and rotation."""

from datetime import UTC, datetime, timedelta

CREDENTIAL_METADATA_KEYS = {
    "id",
    "name",
    "type",
    "expires_at",
    "last_used_at",
    "revoked",
    "created_at",
}


def _product(client, headers, code="CRED", *, auto_activate=True):
    response = client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "code": code,
            "name": code,
            "auto_activate": auto_activate,
            "thing_model": {"properties": []},
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _device(client, headers, code, product_id):
    response = client.post(
        "/api/v1/devices",
        headers=headers,
        json={"code": code, "name": code, "product_id": product_id},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _issue(client, headers, device_id, **body):
    return client.post(
        f"/api/v1/devices/{device_id}/credentials", headers=headers, json=body or None
    )


def _tenant_headers(client, db, code, username):
    from induhub.modules.tenant.schemas import TenantCreate
    from induhub.modules.tenant.service import create_tenant

    create_tenant(
        db,
        TenantCreate(
            code=code,
            name=code,
            admin_username=username,
            admin_password=f"{username}123",
        ),
    )
    token = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": f"{username}123"},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_p0_no_body_credential_creation_uses_defaults(client, auth_headers):
    product = _product(client, auth_headers, "P0CRED")
    device = _device(client, auth_headers, "P0CRED-D", product["id"])

    created = client.post(
        f"/api/v1/devices/{device['id']}/credentials", headers=auth_headers
    )

    assert created.status_code == 201, created.text
    body = created.json()
    assert body["credential_id"]
    assert body["secret"]

    listed = client.get(
        f"/api/v1/devices/{device['id']}/credentials", headers=auth_headers
    )
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert len(items) == 1
    assert items[0]["name"] == "default"
    assert items[0]["type"] == "secret"
    assert items[0]["expires_at"] is None
    assert items[0]["last_used_at"] is None
    assert items[0]["revoked"] is False


def test_list_credentials_returns_metadata_only(client, auth_headers):
    product = _product(client, auth_headers, "META")
    device = _device(client, auth_headers, "META-D", product["id"])
    expires_at = (datetime.now(UTC) + timedelta(days=30)).isoformat()

    created = _issue(
        client, auth_headers, device["id"], name="primary", expires_at=expires_at
    )
    assert created.status_code == 201, created.text

    listed = client.get(
        f"/api/v1/devices/{device['id']}/credentials", headers=auth_headers
    )
    assert listed.status_code == 200, listed.text
    item = listed.json()["items"][0]

    assert set(item) == CREDENTIAL_METADATA_KEYS
    assert "secret" not in item
    assert "secret_hash" not in item
    assert item["id"] == created.json()["credential_id"]
    assert item["name"] == "primary"
    assert item["type"] == "secret"
    assert item["expires_at"] is not None
    assert item["revoked"] is False
    assert item["created_at"]


def test_expired_credential_is_rejected(client, db, auth_headers):
    from induhub.modules.device.service import authenticate_device

    product = _product(client, auth_headers, "EXP")
    device = _device(client, auth_headers, "EXP-D", product["id"])

    created = _issue(
        client,
        auth_headers,
        device["id"],
        name="old",
        expires_at="2020-01-01T00:00:00Z",
    )
    assert created.status_code == 201, created.text

    assert authenticate_device(db, "EXP-D", created.json()["secret"]) is None


def test_naive_sqlite_expiry_is_normalized(client, db, auth_headers):
    from induhub.modules.device.models import DeviceCredential
    from induhub.modules.device.service import authenticate_device

    product = _product(client, auth_headers, "NAIVE")
    device = _device(client, auth_headers, "NAIVE-D", product["id"])
    secret = _issue(client, auth_headers, device["id"]).json()["secret"]

    credential = db.query(DeviceCredential).filter_by(device_id=device["id"]).one()
    credential.expires_at = datetime(2020, 1, 1)  # naive, as SQLite returns it
    db.commit()

    assert authenticate_device(db, "NAIVE-D", secret) is None


def test_future_expiry_authenticates(client, db, auth_headers):
    from induhub.modules.device.service import authenticate_device

    product = _product(client, auth_headers, "FUTURE")
    device = _device(client, auth_headers, "FUTURE-D", product["id"])
    expires_at = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    secret = _issue(
        client, auth_headers, device["id"], expires_at=expires_at
    ).json()["secret"]

    assert authenticate_device(db, "FUTURE-D", secret) is not None


def test_revoked_credential_is_rejected(client, db, auth_headers):
    from induhub.modules.device.service import authenticate_device

    product = _product(client, auth_headers, "REV")
    device = _device(client, auth_headers, "REV-D", product["id"])
    created = _issue(client, auth_headers, device["id"]).json()

    assert authenticate_device(db, "REV-D", created["secret"]) is not None
    revoked = client.post(
        f"/api/v1/devices/{device['id']}/credentials/{created['credential_id']}/revoke",
        headers=auth_headers,
    )
    assert revoked.status_code == 200, revoked.text
    assert authenticate_device(db, "REV-D", created["secret"]) is None


def test_rotation_issues_new_then_revokes_old(client, db, auth_headers):
    from induhub.modules.device.service import authenticate_device

    product = _product(client, auth_headers, "ROT")
    device = _device(client, auth_headers, "ROT-D", product["id"])

    old = _issue(client, auth_headers, device["id"], name="old").json()
    new = _issue(client, auth_headers, device["id"], name="new").json()

    assert authenticate_device(db, "ROT-D", old["secret"]) is not None
    assert authenticate_device(db, "ROT-D", new["secret"]) is not None

    client.post(
        f"/api/v1/devices/{device['id']}/credentials/{old['credential_id']}/revoke",
        headers=auth_headers,
    )

    assert authenticate_device(db, "ROT-D", old["secret"]) is None
    assert authenticate_device(db, "ROT-D", new["secret"]) is not None

    listed = client.get(
        f"/api/v1/devices/{device['id']}/credentials", headers=auth_headers
    ).json()["items"]
    by_name = {item["name"]: item for item in listed}
    assert by_name["old"]["revoked"] is True
    assert by_name["new"]["revoked"] is False


def test_last_used_at_updated_only_after_successful_match(client, db, auth_headers):
    from induhub.modules.device.models import DeviceCredential
    from induhub.modules.device.service import authenticate_device

    product = _product(client, auth_headers, "USED")
    device = _device(client, auth_headers, "USED-D", product["id"])
    secret = _issue(client, auth_headers, device["id"]).json()["secret"]

    credential = db.query(DeviceCredential).filter_by(device_id=device["id"]).one()
    assert credential.last_used_at is None

    assert authenticate_device(db, "USED-D", "wrong-secret") is None
    db.refresh(credential)
    assert credential.last_used_at is None

    assert authenticate_device(db, "USED-D", secret) is not None
    db.refresh(credential)
    assert credential.last_used_at is not None


def test_retired_device_cannot_issue_credential(client, db, auth_headers):
    from induhub.modules.device.models import Device

    product = _product(client, auth_headers, "RETIRED")
    device = _device(client, auth_headers, "RETIRED-D", product["id"])
    model = db.get(Device, device["id"])
    model.lifecycle_status = "retired"
    db.commit()

    response = _issue(client, auth_headers, device["id"])

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "CONFLICT_DEVICE_STATE"


def test_disabled_device_cannot_issue_credential(client, db, auth_headers):
    from induhub.modules.device.models import Device

    product = _product(client, auth_headers, "DISABLED")
    device = _device(client, auth_headers, "DISABLED-D", product["id"])
    model = db.get(Device, device["id"])
    model.lifecycle_status = "disabled"
    db.commit()

    response = _issue(client, auth_headers, device["id"])

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "CONFLICT_DEVICE_STATE"


def test_pre_registered_device_can_issue_credential(client, auth_headers):
    product = _product(client, auth_headers, "PREREG", auto_activate=False)
    device = _device(client, auth_headers, "PREREG-D", product["id"])
    assert device["lifecycle_status"] == "pre_registered"

    response = _issue(client, auth_headers, device["id"])

    assert response.status_code == 201, response.text


def test_cross_tenant_cannot_list_or_revoke_credentials(client, db, auth_headers):
    from induhub.modules.device.models import DeviceCredential

    other = _tenant_headers(client, db, "CREDX", "credadmin")
    product = _product(client, other, "CREDX-P")
    device = _device(client, other, "CREDX-D", product["id"])
    created = _issue(client, other, device["id"]).json()

    listed = client.get(
        f"/api/v1/devices/{device['id']}/credentials", headers=auth_headers
    )
    assert listed.status_code == 403
    assert listed.json()["code"] == "PERM_DENIED"

    revoked = client.post(
        f"/api/v1/devices/{device['id']}/credentials/"
        f"{created['credential_id']}/revoke",
        headers=auth_headers,
    )
    assert revoked.status_code == 403
    assert revoked.json()["code"] == "PERM_DENIED"

    credential = db.get(DeviceCredential, created["credential_id"])
    db.refresh(credential)
    assert credential.revoked is False

    # The owning tenant still sees its credential.
    owner_list = client.get(
        f"/api/v1/devices/{device['id']}/credentials", headers=other
    )
    assert owner_list.status_code == 200
    assert [item["id"] for item in owner_list.json()["items"]] == [
        created["credential_id"]
    ]
