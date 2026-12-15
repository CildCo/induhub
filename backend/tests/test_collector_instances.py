from induhub.core.config import settings
from induhub.modules.driver.models import Driver, DriverInstance


def _driver(db, tenant_id: int) -> Driver:
    driver = Driver(
        tenant_id=tenant_id,
        code="test-modbus",
        name="Test Modbus",
        version="1.0.0",
        protocol="modbus-tcp",
        manifest={},
        checksum="0" * 64,
    )
    db.add(driver)
    db.flush()
    return driver


def _instance(db, tenant_id: int, driver_id: int, name: str, status: str, runtime: str):
    instance = DriverInstance(
        tenant_id=tenant_id,
        driver_id=driver_id,
        name=name,
        runtime=runtime,
        status=status,
        config={},
    )
    db.add(instance)
    db.flush()
    return instance


def test_collector_instances_lists_running_python_instances(client, db, admin):
    driver = _driver(db, admin.tenant_id)
    running = _instance(db, admin.tenant_id, driver.id, "运行中", "running", "python")
    _instance(db, admin.tenant_id, driver.id, "已停止", "stopped", "python")
    _instance(db, admin.tenant_id, driver.id, "自定义", "running", "node-red")
    db.commit()

    response = client.get(
        "/api/v1/internal/collector-instances",
        headers={"X-Collector-Token": settings.collector_token},
    )
    assert response.status_code == 200, response.text
    assert response.json()["items"] == [running.id]


def test_collector_instances_requires_the_bootstrap_token(client, db):
    missing = client.get("/api/v1/internal/collector-instances")
    assert missing.status_code == 403
    wrong = client.get(
        "/api/v1/internal/collector-instances",
        headers={"X-Collector-Token": "wrong"},
    )
    assert wrong.status_code == 403
