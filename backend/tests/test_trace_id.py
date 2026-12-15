import re

HEX32 = re.compile(r"^[0-9a-f]{32}$")


def _trace_id(response) -> str:
    return response.headers["X-Trace-Id"]


def test_normal_response_has_generated_trace_id(client):
    response = client.get("/api/v1/system/health")

    assert response.status_code == 200
    assert HEX32.fullmatch(_trace_id(response))


def test_valid_incoming_trace_id_is_echoed(client):
    response = client.get(
        "/api/v1/system/health",
        headers={"X-Trace-Id": "client.trace-123"},
    )

    assert _trace_id(response) == "client.trace-123"


def test_invalid_incoming_trace_id_is_replaced(client):
    response = client.get(
        "/api/v1/system/health",
        headers={"X-Trace-Id": "not valid!"},
    )

    trace_id = _trace_id(response)
    assert trace_id != "not valid!"
    assert HEX32.fullmatch(trace_id)


def test_app_error_envelope_reuses_response_trace_id(client, admin, auth_headers):
    created = client.post(
        "/api/v1/users",
        headers=auth_headers,
        json={"username": "tracedup", "password": "traced123"},
    )
    assert created.status_code == 201, created.text

    response = client.post(
        "/api/v1/users",
        headers={**auth_headers, "X-Trace-Id": "envelope.trace-42"},
        json={"username": "tracedup", "password": "traced123"},
    )

    assert response.status_code == 409
    assert _trace_id(response) == "envelope.trace-42"
    assert response.json()["trace_id"] == "envelope.trace-42"


def test_mutation_audit_row_records_response_trace_id(
    client, db, admin, auth_headers
):
    from induhub.modules.audit.models import AuditEvent

    response = client.post(
        "/api/v1/users",
        headers={**auth_headers, "X-Trace-Id": "audit.trace-99"},
        json={"username": "traced", "password": "traced123"},
    )
    assert response.status_code == 201, response.text
    trace_id = _trace_id(response)
    assert trace_id == "audit.trace-99"

    db.expire_all()
    event = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "POST /api/v1/users")
        .one()
    )
    assert event.trace_id == trace_id
