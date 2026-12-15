"""Scheduled report definitions and CSV downloads."""

from __future__ import annotations

from induhub.modules.device.models import Device
from induhub.modules.product.models import Product


def _device(db, tenant_id: int, code: str = "REPORT-DEV") -> Device:
    product = Product(tenant_id=tenant_id, code=f"P-{code}", name="P")
    db.add(product)
    db.flush()
    device = Device(
        tenant_id=tenant_id,
        product_id=product.id,
        code=code,
        name=code,
        lifecycle_status="active",
    )
    db.add(device)
    db.commit()
    return device


def test_report_create_run_and_download(client, db, admin, auth_headers):
    device = _device(db, admin.tenant_id)
    created = client.post(
        "/api/v1/reports",
        headers=auth_headers,
        json={
            "name": "每日报表",
            "device_ids": [device.id],
            "point_codes": ["T01"],
            "period": "daily",
            "hour": 8,
            "channel_ids": [],
            "enabled": True,
        },
    )
    assert created.status_code == 201, created.text
    report = created.json()
    assert report["name"] == "每日报表"
    run = client.post(
        f"/api/v1/reports/{report['id']}/run", headers=auth_headers
    )
    assert run.status_code == 200, run.text
    payload = run.json()
    assert payload["status"] == "completed"
    download = client.get(
        f"/api/v1/reports/runs/{payload['id']}/download", headers=auth_headers
    )
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("text/csv")
    assert b"device_code,point_code,time,value,quality" in download.content
    runs = client.get(
        f"/api/v1/reports/{report['id']}/runs", headers=auth_headers
    )
    assert runs.status_code == 200
    assert runs.json()["items"][0]["id"] == payload["id"]
    listed = client.get("/api/v1/reports", headers=auth_headers)
    assert listed.status_code == 200
    assert listed.json()["items"][0]["id"] == report["id"]


def test_report_rejects_foreign_device(client, db, admin, auth_headers):
    response = client.post(
        "/api/v1/reports",
        headers=auth_headers,
        json={
            "name": "坏报表",
            "device_ids": [999999],
            "point_codes": ["T01"],
            "period": "daily",
            "hour": 8,
            "channel_ids": [],
        },
    )
    assert response.status_code == 422


def test_report_xlsx_download_and_custom_columns(client, db, admin, auth_headers):
    device = _device(db, admin.tenant_id, code="REPORT-XLSX")
    created = client.post(
        "/api/v1/reports",
        headers=auth_headers,
        json={
            "name": "Excel 报表",
            "device_ids": [device.id],
            "point_codes": ["T01"],
            "period": "daily",
            "format": "xlsx",
            "columns": ["time", "value"],
            "hour": 8,
            "channel_ids": [],
        },
    )
    assert created.status_code == 201, created.text
    report = created.json()
    assert report["format"] == "xlsx"
    assert report["columns"] == ["time", "value"]
    run = client.post(
        f"/api/v1/reports/{report['id']}/run", headers=auth_headers
    )
    assert run.status_code == 200, run.text
    download = client.get(
        f"/api/v1/reports/runs/{run.json()['id']}/download",
        headers=auth_headers,
    )
    assert download.status_code == 200
    assert "spreadsheetml" in download.headers["content-type"]
    assert download.content.startswith(b"PK")


def test_report_rejects_bad_format(client, db, admin, auth_headers):
    device = _device(db, admin.tenant_id, code="REPORT-BAD")
    response = client.post(
        "/api/v1/reports",
        headers=auth_headers,
        json={
            "name": "坏格式",
            "device_ids": [device.id],
            "point_codes": ["T01"],
            "format": "pdf",
        },
    )
    assert response.status_code == 422
