import logging
import os
import socket
import threading
import time
from datetime import UTC, datetime

import induhub.models  # noqa: F401
from induhub.core.db import SessionLocal
from induhub.modules.approval import service as approval_service
from induhub.modules.command.worker import expire_commands
from induhub.modules.device.service import mark_offline_devices
from induhub.modules.driver import provisioner
from induhub.modules.driver.internal_ingest import cleanup_ingest_batches
from induhub.modules.report import service as report_service
from induhub.modules.rules import alarm_service, ops_service
from induhub.modules.rules.delivery import process_due_deliveries
from induhub.modules.tenant import retention_service
from induhub.modules.worker import heartbeat

logger = logging.getLogger(__name__)

COMMAND_SWEEP_SECONDS = 5
OFFLINE_SWEEP_EVERY = 12  # 12 * 5s = 60s
DELIVERY_SWEEP_SECONDS = 5
DELIVERY_BATCH = 50
RETENTION_SWEEP_SECONDS = 3600
_last_retention = 0.0


SWEEPS: dict[str, dict] = {}


def _run_sweep(name: str, sweep) -> None:
    started = time.monotonic()
    try:
        with SessionLocal() as db:
            sweep(db)
        SWEEPS[name] = {
            "ok": True,
            "duration_ms": round((time.monotonic() - started) * 1000, 1),
            "at": datetime.now(UTC).isoformat(),
        }
    except Exception:
        # Keep the worker alive on transient database or network errors.
        SWEEPS[name] = {
            "ok": False,
            "duration_ms": round((time.monotonic() - started) * 1000, 1),
            "at": datetime.now(UTC).isoformat(),
        }
        logger.exception("worker sweep %s failed", name)


def process_deliveries_once(limit: int = DELIVERY_BATCH) -> int:
    """Run one delivery batch with its own session (also used by tests)."""
    with SessionLocal() as db:
        return process_due_deliveries(db, limit=limit)


def _delivery_loop() -> None:
    """Deliver notifications off the command/offline loop.

    Network sends can take up to the HTTP/SMTP timeout, so they must not delay
    command expiry or offline sweeps.
    """
    while True:
        try:
            process_deliveries_once()
        except Exception:
            logger.exception("worker delivery sweep failed")
        time.sleep(DELIVERY_SWEEP_SECONDS)


def main() -> None:
    threading.Thread(
        target=_delivery_loop, name="notification-delivery", daemon=True
    ).start()
    iteration = 0
    global _last_retention
    started_at = datetime.now(UTC)
    worker_id = f"{socket.gethostname()}-{os.getpid()}"
    while True:
        _run_sweep("commands", expire_commands)
        _run_sweep("approvals", approval_service.expire_due)
        if iteration % OFFLINE_SWEEP_EVERY == 0:
            _run_sweep("offline", mark_offline_devices)
            _run_sweep("ingest-batches", cleanup_ingest_batches)
            _run_sweep("driver-hosts", provisioner.reconcile)
            _run_sweep("alarm-escalations", ops_service.run_escalations)
            _run_sweep("alarm-silences", alarm_service.expire_due_silences)
            _run_sweep("reports", report_service.run_due)
        if time.monotonic() - _last_retention >= RETENTION_SWEEP_SECONDS:
            _run_sweep("retention", retention_service.cleanup)
            _last_retention = time.monotonic()
        if iteration % OFFLINE_SWEEP_EVERY == 0:
            _run_sweep(
                "heartbeat",
                lambda db: heartbeat.beat(
                    db, worker_id, started_at, dict(SWEEPS)
                ),
            )
        iteration += 1
        time.sleep(COMMAND_SWEEP_SECONDS)


if __name__ == "__main__":
    main()
