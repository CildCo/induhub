import csv
import io
import re
from datetime import UTC, datetime, timedelta

import pytest

from induhub.ingest.normalize import normalize_payload
from induhub.modules.device.models import Device
from induhub.modules.telemetry import service
from induhub.modules.telemetry.service import iter_export_csv, write_readings

START = datetime(2026, 11, 20, tzinfo=UTC)
END = START + timedelta(days=1)


def _seed_api(client, headers, points=(("T01", "number"), ("H01", "string"))):
    product = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": "PQ", "name": "P", "thing_model": {"properties": []}},
    ).json()
    device = client.post(
        "/api/v1/devices",
        headers=headers,
        json={"code": "DQ", "name": "D", "product_id": product["id"]},
    ).json()
    for code, data_type in points:
        response = client.post(
            f"/api/v1/devices/{device['id']}/points",
            headers=headers,
            json={"code": code, "name": code, "data_type": data_type},
        )
        assert response.status_code in (200, 201), response.text
    return device


def _write(db, device, ts, values):
    model = db.get(Device, device["id"])
    write_readings(db, model, normalize_payload({"ts": ts, "points": values}))


def _export_url(device_id, extra=""):
    return (
        f"/api/v1/telemetry/export?device_id={device_id}"
        "&start=2026-11-20T00:00:00Z&end=2026-11-21T00:00:00Z" + extra
    )


def _parse_csv(body: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(body)))


def test_export_streams_csv_with_attachment_headers(
    client, db, admin, auth_headers
):
    device = _seed_api(client, auth_headers)
    _write(
        db,
        device,
        "2026-11-20T08:00:00Z",
        {"T01": 20.0, "H01": "开启,关闭"},
    )
    _write(db, device, "2026-11-20T08:15:00Z", {"T01": 21.5})

    response = client.get(_export_url(device["id"]), headers=auth_headers)

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert re.fullmatch(
        r'attachment; filename="telemetry-DQ-\d{8}T\d{6}\.csv"',
        response.headers["content-disposition"],
    )
    assert _parse_csv(response.text) == [
        ["time", "device_code", "point_code", "value", "quality"],
        ["2026-11-20T08:00:00+00:00", "DQ", "T01", "20.0", "0"],
        ["2026-11-20T08:00:00+00:00", "DQ", "H01", "开启,关闭", "0"],
        ["2026-11-20T08:15:00+00:00", "DQ", "T01", "21.5", "0"],
    ]


def test_export_filters_point_codes_when_given(client, db, admin, auth_headers):
    device = _seed_api(client, auth_headers)
    _write(
        db,
        device,
        "2026-11-20T08:00:00Z",
        {"T01": 20.0, "H01": "OPEN"},
    )
    _write(db, device, "2026-11-20T08:15:00Z", {"T01": 21.5})

    response = client.get(
        _export_url(device["id"], "&point_codes=T01"), headers=auth_headers
    )

    assert response.status_code == 200, response.text
    codes = [row[2] for row in _parse_csv(response.text)[1:]]
    assert codes == ["T01", "T01"]


def test_export_unknown_point_code_returns_404(client, db, admin, auth_headers):
    device = _seed_api(client, auth_headers)

    response = client.get(
        _export_url(device["id"], "&point_codes=T01,NOPE"), headers=auth_headers
    )

    assert response.status_code == 404
    body = response.json()
    assert body["code"] == "NOT_FOUND_POINT"
    assert body["details"]["missing"] == ["NOPE"]


def test_export_rejects_non_raw_resolution(client, db, admin, auth_headers):
    device = _seed_api(client, auth_headers)

    response = client.get(
        _export_url(device["id"], "&resolution=1m"), headers=auth_headers
    )

    assert response.status_code == 422
    assert response.json()["code"] == "EXPORT_RESOLUTION_UNSUPPORTED"


def test_export_is_tenant_scoped(client, db, admin, auth_headers):
    from induhub.modules.point.models import Point
    from induhub.modules.product.models import Product
    from induhub.modules.tenant.models import Tenant

    tenant = Tenant(code="other", name="Other")
    db.add(tenant)
    db.flush()
    product = Product(tenant_id=tenant.id, code="OP", name="OP", thing_model={})
    db.add(product)
    db.flush()
    other = Device(
        tenant_id=tenant.id,
        product_id=product.id,
        code="OD",
        name="OD",
    )
    db.add(other)
    db.flush()
    db.add(
        Point(
            tenant_id=tenant.id,
            device_id=other.id,
            code="T01",
            name="T",
            data_type="number",
        )
    )
    db.commit()

    response = client.get(_export_url(other.id), headers=auth_headers)

    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def _seed_direct(db, count=5):
    from induhub.modules.point.models import Point
    from induhub.modules.product.models import Product
    from induhub.modules.tenant.models import Tenant

    tenant = Tenant(code="default", name="Default")
    db.add(tenant)
    db.flush()
    product = Product(tenant_id=tenant.id, code="P", name="P", thing_model={})
    db.add(product)
    db.flush()
    device = Device(
        tenant_id=tenant.id,
        product_id=product.id,
        code="D",
        name="D",
        lifecycle_status="active",
    )
    db.add(device)
    db.flush()
    db.add(
        Point(
            tenant_id=tenant.id,
            device_id=device.id,
            code="T01",
            name="T",
            data_type="number",
        )
    )
    db.commit()
    for index in range(count):
        minute = index * 5
        write_readings(
            db,
            device,
            normalize_payload(
                {"ts": f"2026-11-20T08:{minute:02d}:00Z", "points": {"T01": float(index)}}
            ),
        )
    return device


def test_export_streams_batches_without_duplicates(db):
    device = _seed_direct(db, count=5)

    chunks = list(
        iter_export_csv(db, device, START, END, batch_size=2, max_rows=100)
    )

    # Header chunk plus ceil(5 / 2) row chunks, proving batched streaming.
    assert len(chunks) == 4
    rows = _parse_csv("".join(chunks))
    assert [row[3] for row in rows[1:]] == ["0.0", "1.0", "2.0", "3.0", "4.0"]


def test_export_stops_at_row_cap_without_marker(db):
    device = _seed_direct(db, count=5)

    chunks = list(
        iter_export_csv(db, device, START, END, batch_size=2, max_rows=3)
    )

    rows = _parse_csv("".join(chunks))
    assert len(rows) == 4  # header + 3 data rows
    assert [row[3] for row in rows[1:]] == ["0.0", "1.0", "2.0"]
    assert chunks[-1].strip().splitlines()[-1].split(",")[3] == "2.0"


def test_export_filename_is_sanitized(db):
    assert re.fullmatch(
        r"telemetry-DQ_A_1-\d{8}T\d{6}\.csv", service.export_filename('DQ/A"1')
    )


@pytest.mark.parametrize("value", [0, 0.0, 1e-05])
def test_export_keeps_zero_values(db, value):
    from induhub.modules.point.models import Point
    from induhub.modules.product.models import Product
    from induhub.modules.tenant.models import Tenant

    tenant = Tenant(code="default", name="Default")
    db.add(tenant)
    db.flush()
    product = Product(tenant_id=tenant.id, code="P", name="P", thing_model={})
    db.add(product)
    db.flush()
    device = Device(
        tenant_id=tenant.id,
        product_id=product.id,
        code="D",
        name="D",
        lifecycle_status="active",
    )
    db.add(device)
    db.flush()
    db.add(
        Point(
            tenant_id=tenant.id,
            device_id=device.id,
            code="T01",
            name="T",
            data_type="number",
        )
    )
    db.commit()
    write_readings(
        db,
        device,
        normalize_payload({"ts": "2026-11-20T08:00:00Z", "points": {"T01": value}}),
    )

    rows = _parse_csv(
        "".join(iter_export_csv(db, device, START, END))
    )
    assert rows[1][3] == str(float(value))


def test_export_neutralizes_spreadsheet_formulas(client, db, admin, auth_headers):
    device = _seed_api(client, auth_headers)
    _write(
        db,
        device,
        "2026-11-20T08:00:00Z",
        {"H01": '=HYPERLINK("http://example.invalid","x")'},
    )

    response = client.get(_export_url(device["id"]), headers=auth_headers)

    assert response.status_code == 200, response.text
    rows = _parse_csv(response.text)
    assert rows[1][3] == '\'=HYPERLINK("http://example.invalid","x")'
