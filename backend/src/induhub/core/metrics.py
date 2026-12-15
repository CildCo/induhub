"""Prometheus metrics for the API process.

The registry is intentionally isolated from ``prometheus_client.REGISTRY`` so
the process/platform collectors are not exposed and label cardinality stays
under our control. Labels never carry tenant ids, device codes or secrets.
"""

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

registry = CollectorRegistry()

http_requests_total = Counter(
    "induhub_http_requests_total",
    "HTTP requests handled by the API.",
    ("method", "route", "status"),
    registry=registry,
)
http_request_seconds = Histogram(
    "induhub_http_request_seconds",
    "HTTP request duration in seconds.",
    ("method", "route"),
    registry=registry,
)
readings_ingested_total = Counter(
    "induhub_readings_ingested_total",
    "Telemetry readings newly inserted.",
    registry=registry,
)
alarms_active = Gauge(
    "induhub_alarms_active",
    "Alarms currently in the active state, across all tenants.",
    registry=registry,
)
notification_deliveries_total = Counter(
    "induhub_notification_deliveries_total",
    "Notification delivery attempts by outcome.",
    ("status",),
    registry=registry,
)
db_up = Gauge(
    "induhub_db_up",
    "Whether the API can reach the database (1) or not (0).",
    registry=registry,
)


def observe_http(
    method: str, route: str, status: int, seconds: float
) -> None:
    """Record one HTTP request against its route template, not raw path."""
    http_requests_total.labels(
        method=method, route=route, status=str(status)
    ).inc()
    http_request_seconds.labels(method=method, route=route).observe(seconds)


def add_readings(n: int) -> None:
    """Count only readings that were actually inserted."""
    if n > 0:
        readings_ingested_total.inc(n)


def add_delivery(status: str) -> None:
    """Record one delivery attempt outcome: sent, failed or retry."""
    notification_deliveries_total.labels(status=status).inc()


def set_active_alarms(n: int) -> None:
    alarms_active.set(n)


def set_db_up(up: bool) -> None:
    db_up.set(1 if up else 0)
