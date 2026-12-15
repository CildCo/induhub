"""Tenant audit CSV export."""

from __future__ import annotations


def test_audit_export_returns_csv(client, auth_headers):
    response = client.get("/api/v1/audit-events/export", headers=auth_headers)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.content.startswith(b"id,time,tenant_id,user_id,action")


def test_audit_hash_chain_verifies(client, db, admin, auth_headers):
    from induhub.modules.audit import service

    for index in range(3):
        service.record_audit(
            db,
            tenant_id=admin.tenant_id,
            user_id=admin.id,
            action=f"test.chain.{index}",
        )
    result = client.get(
        "/api/v1/audit-events/verify", headers=auth_headers
    )
    assert result.status_code == 200
    body = result.json()
    assert body["ok"] is True
    assert body["checked"] >= 3
