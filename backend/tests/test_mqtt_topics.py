import pytest

from induhub.core.mqtt_topics import parse_topic


def _shape(topic):
    identity = parse_topic(topic)
    assert identity is not None
    return (
        identity.tenant_code,
        identity.device_code,
        identity.message_type,
        identity.qualified,
    )


def test_legacy_and_qualified_topics_are_distinguished():
    assert _shape("iot/v1/D1/telemetry") == ("default", "D1", "telemetry", False)
    assert _shape("iot/v1/D1/shadow/reported") == (
        "default",
        "D1",
        "shadow/reported",
        False,
    )
    assert _shape("iot/v1/TA/D1/telemetry") == ("TA", "D1", "telemetry", True)
    assert _shape("iot/v1/TA/D1/shadow/reported") == (
        "TA",
        "D1",
        "shadow/reported",
        True,
    )


@pytest.mark.parametrize("suffix", ["reported", "desired", "delta"])
def test_legacy_and_qualified_shadow_suffixes_parse(suffix):
    assert _shape(f"iot/v1/D1/shadow/{suffix}") == (
        "default",
        "D1",
        f"shadow/{suffix}",
        False,
    )
    assert _shape(f"iot/v1/TA/D1/shadow/{suffix}") == (
        "TA",
        "D1",
        f"shadow/{suffix}",
        True,
    )


@pytest.mark.parametrize("message_type", ["telemetry", "event", "command", "command_reply"])
def test_inbound_types_parse_in_both_shapes(message_type):
    assert _shape(f"iot/v1/D1/{message_type}")[2] == message_type
    assert _shape(f"iot/v1/TA/D1/{message_type}") == (
        "TA",
        "D1",
        message_type,
        True,
    )


def test_shadow_shape_wins_over_qualified_shape():
    # ``iot/v1/D1/shadow/reported`` is a legacy shadow topic for device D1, not
    # a qualified topic for tenant D1, device shadow, type reported.
    assert _shape("iot/v1/D1/shadow/reported") == (
        "default",
        "D1",
        "shadow/reported",
        False,
    )
    # A tenant actually named ``shadow`` is still reachable when the message
    # type is a known inbound type.
    assert _shape("iot/v1/shadow/D1/telemetry") == (
        "shadow",
        "D1",
        "telemetry",
        True,
    )


@pytest.mark.parametrize(
    "topic",
    [
        "",
        "iot",
        "iot/v1",
        "iot/v1/D1",
        "iot/v1/D1/unknown",
        "iot/v1/D1/shadow",
        "iot/v1/D1/shadow/unknown",
        "iot/v1/TA/D1/shadow",
        "iot/v1/TA/D1/shadow/unknown",
        "iot/v2/D1/telemetry",
        "other/v1/D1/telemetry",
        "iot/v1/TA/D1/telemetry/extra",
    ],
)
def test_malformed_topics_return_none(topic):
    assert parse_topic(topic) is None


# --- ACL ---


def _seed_device(client, headers, code="D1"):
    product = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": f"P-{code}", "name": "P", "thing_model": {"properties": []}},
    ).json()
    device = client.post(
        "/api/v1/devices",
        headers=headers,
        json={"code": code, "name": code, "product_id": product["id"]},
    ).json()
    client.post(f"/api/v1/devices/{device['id']}/credentials", headers=headers)
    return device


def _acl(client, username, topic, acc=2):
    return client.post(
        "/api/v1/auth/mqtt/acl",
        json={"username": username, "topic": topic, "acc": acc},
    )


def _tenant_admin_headers(client, db, code="TA", username="taadmin"):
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


@pytest.mark.parametrize(
    "suffix",
    ["telemetry", "event", "command_reply", "shadow/reported"],
)
def test_acl_allows_device_publish_topics(client, auth_headers, suffix):
    _seed_device(client, auth_headers)
    response = _acl(client, "D1", f"iot/v1/D1/{suffix}")
    assert response.status_code == 200, response.text


@pytest.mark.parametrize(
    "suffix",
    ["shadow/desired", "shadow/delta", "command"],
)
def test_acl_rejects_device_platform_only_topics(client, auth_headers, suffix):
    _seed_device(client, auth_headers)
    response = _acl(client, "D1", f"iot/v1/D1/{suffix}")
    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_acl_rejects_qualified_shape_for_legacy_device(client, auth_headers):
    _seed_device(client, auth_headers)
    response = _acl(client, "D1", "iot/v1/TA/D1/telemetry")
    assert response.status_code == 403


def test_acl_rejects_foreign_shadow_topic(client, auth_headers):
    _seed_device(client, auth_headers)
    response = _acl(client, "D1", "iot/v1/OTHER/shadow/reported")
    assert response.status_code == 403


def test_acl_allows_qualified_device_topics(client, db, auth_headers):
    headers = _tenant_admin_headers(client, db)
    _seed_device(client, headers, code="D1")

    allowed = _acl(client, "TA/D1", "iot/v1/TA/D1/shadow/reported")
    assert allowed.status_code == 200, allowed.text
    legacy = _acl(client, "TA/D1", "iot/v1/D1/telemetry")
    assert legacy.status_code == 403


@pytest.mark.parametrize("suffix", ["shadow/desired", "shadow/delta", "command"])
def test_acl_allows_legacy_downlink_subscribe(client, auth_headers, suffix):
    _seed_device(client, auth_headers)
    response = _acl(client, "D1", f"iot/v1/D1/{suffix}", acc=4)
    assert response.status_code == 200, response.text


def test_acl_allows_default_tenant_qualified_subscribe_prefix(client, auth_headers):
    _seed_device(client, auth_headers)
    response = _acl(client, "D1", "iot/v1/default/D1/#", acc=4)
    assert response.status_code == 200, response.text


def test_acl_rejects_default_legacy_wildcard_subscribe(client, auth_headers):
    # ``iot/v1/D1/#`` would also match another tenant's qualified topics such
    # as ``iot/v1/D1/{other}/telemetry``.
    _seed_device(client, auth_headers)
    response = _acl(client, "D1", "iot/v1/D1/#", acc=4)
    assert response.status_code == 403


def test_acl_rejects_cross_tenant_downlink_subscribe(client, auth_headers):
    _seed_device(client, auth_headers)
    for topic in (
        "iot/v1/TA/D1/#",
        "iot/v1/TA/D1/shadow/desired",
        "iot/v1/OTHER/shadow/desired",
    ):
        response = _acl(client, "D1", topic, acc=4)
        assert response.status_code == 403, topic


def test_acl_allows_qualified_downlink_subscribe(client, db):
    headers = _tenant_admin_headers(client, db)
    _seed_device(client, headers, code="D1")

    allowed = _acl(client, "TA/D1", "iot/v1/TA/D1/#", acc=4)
    assert allowed.status_code == 200, allowed.text
    legacy = _acl(client, "TA/D1", "iot/v1/D1/shadow/desired", acc=4)
    assert legacy.status_code == 403


def test_acl_rejects_cross_tenant_qualified_subscribe(client, db):
    headers = _tenant_admin_headers(client, db)
    _seed_device(client, headers, code="D1")
    for topic in ("iot/v1/OTHER/D1/#", "iot/v1/TA/OTHER/#"):
        response = _acl(client, "TA/D1", topic, acc=4)
        assert response.status_code == 403, topic


@pytest.mark.parametrize("acc", [1, 8])
def test_acl_read_and_unsubscribe_bits_use_downlink_rule(
    client, auth_headers, acc
):
    _seed_device(client, auth_headers)
    allowed = _acl(client, "D1", "iot/v1/D1/shadow/desired", acc=acc)
    assert allowed.status_code == 200, allowed.text
    denied = _acl(client, "D1", "iot/v1/TA/D1/shadow/desired", acc=acc)
    assert denied.status_code == 403


@pytest.mark.parametrize(
    "suffix",
    ["shadow/desired", "shadow/delta", "command", "shadow/#"],
)
def test_acl_allows_concrete_qualified_downlink_subscribe(client, db, suffix):
    headers = _tenant_admin_headers(client, db)
    _seed_device(client, headers, code="D1")

    response = _acl(client, "TA/D1", f"iot/v1/TA/D1/{suffix}", acc=4)
    assert response.status_code == 200, response.text


def test_acl_rejects_foreign_concrete_qualified_downlink_subscribe(client, db):
    headers = _tenant_admin_headers(client, db)
    _seed_device(client, headers, code="D1")

    for topic in (
        "iot/v1/OTHER/D1/shadow/desired",
        "iot/v1/TA/OTHER/shadow/delta",
        "iot/v1/TA/OTHER/command",
    ):
        response = _acl(client, "TA/D1", topic, acc=4)
        assert response.status_code == 403, topic


def test_acl_legacy_telemetry_publish_and_subscribe_unchanged(
    client, auth_headers
):
    _seed_device(client, auth_headers)
    assert _acl(client, "D1", "iot/v1/D1/telemetry", acc=2).status_code == 200
    assert _acl(client, "D1", "iot/v1/D1/telemetry", acc=4).status_code == 403


def test_acl_denies_zero_access(client, auth_headers):
    _seed_device(client, auth_headers)
    response = _acl(client, "D1", "iot/v1/D1/telemetry", acc=0)
    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_acl_rejects_unknown_access_bits(client, auth_headers):
    _seed_device(client, auth_headers)
    response = _acl(client, "D1", "iot/v1/D1/telemetry", acc=16)
    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_acl_combined_bits_deny_when_either_rule_fails(client, auth_headers):
    _seed_device(client, auth_headers)
    # acc=3 is READ|WRITE. A desired topic passes read but not publish.
    assert _acl(client, "D1", "iot/v1/D1/shadow/desired", acc=3).status_code == 403
    # A subscription filter passes read but is not a publishable topic.
    assert _acl(client, "D1", "iot/v1/default/D1/#", acc=3).status_code == 403


def test_acl_combined_bits_deny_foreign_downlink(client, auth_headers):
    _seed_device(client, auth_headers)
    for topic in (
        "iot/v1/TA/D1/#",
        "iot/v1/TA/D1/shadow/desired",
    ):
        response = _acl(client, "D1", topic, acc=3)
        assert response.status_code == 403, topic


def test_acl_combined_bits_allow_when_every_rule_passes(client, db):
    headers = _tenant_admin_headers(client, db)
    _seed_device(client, headers, code="D1")

    # Qualified reported state is publishable and sits under the device's own
    # topic prefix, so READ|WRITE is permitted.
    response = _acl(client, "TA/D1", "iot/v1/TA/D1/shadow/reported", acc=3)
    assert response.status_code == 200, response.text
    # Concrete own telemetry is likewise both publishable and readable.
    telemetry = _acl(client, "TA/D1", "iot/v1/TA/D1/telemetry", acc=3)
    assert telemetry.status_code == 200, telemetry.text


def test_acl_default_device_code_tenant_collision_is_denied(
    client, db, auth_headers
):
    # Tenant TA owns a device literally named ``shadow``.
    headers = _tenant_admin_headers(client, db)
    _seed_device(client, headers, code="shadow")
    # The default tenant has a device whose code equals the tenant code.
    _seed_device(client, auth_headers, code="TA")

    # Raw-prefix matching on ``iot/v1/TA/...`` would let the default device
    # read tenant TA's qualified topics; parsed identity must deny them.
    for topic in (
        "iot/v1/TA/shadow/telemetry",
        "iot/v1/TA/shadow/shadow/reported",
        "iot/v1/TA/shadow/shadow/desired",
    ):
        response = _acl(client, "TA", topic, acc=1)
        assert response.status_code == 403, topic

    wildcard = _acl(client, "TA", "iot/v1/TA/shadow/#", acc=4)
    assert wildcard.status_code == 403

    # The default device's own legacy downlink still works.
    own = _acl(client, "TA", "iot/v1/TA/shadow/desired", acc=1)
    assert own.status_code == 200, own.text


def test_acl_platform_account_keeps_full_access(client):
    from induhub.core.config import settings

    for topic in (
        "iot/v1/D1/shadow/desired",
        "iot/v1/TA/D1/shadow/delta",
        "iot/v1/D1/command",
    ):
        response = client.post(
            "/api/v1/auth/mqtt/acl",
            json={
                "username": settings.mqtt_platform_username,
                "topic": topic,
                "acc": 2,
            },
        )
        assert response.status_code == 200, response.text
