import logging
import time

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import func, select, text
from starlette.types import ASGIApp, Message, Receive, Scope, Send

import induhub.models  # noqa: F401
from induhub.core import metrics
from induhub.core.audit_middleware import AuditMiddleware
from induhub.core.config import settings
from induhub.core.db import SessionLocal
from induhub.core.errors import install_error_handlers
from induhub.core.trace import TraceIdMiddleware
from induhub.modules.approval.router import router as approval_router
from induhub.modules.asset.attribute_router import router as asset_attribute_router
from induhub.modules.asset.router import router as asset_router
from induhub.modules.audit.router import platform_router as audit_platform_router
from induhub.modules.audit.router import router as audit_router
from induhub.modules.command.router import device_router as command_device_router
from induhub.modules.command.router import router as command_router
from induhub.modules.dashboard.public_router import (
    router as dashboard_public_router,
)
from induhub.modules.dashboard.router import router as dashboard_router
from induhub.modules.demo.router import router as demo_router
from induhub.modules.device.certificate_router import (
    router as device_certificate_router,
)
from induhub.modules.device.group_router import router as device_group_router
from induhub.modules.device.router import router as device_router
from induhub.modules.device.tag_router import router as device_tag_router
from induhub.modules.device_package.router import (
    router as device_package_router,
)
from induhub.modules.driver.channel_router import router as driver_channel_router
from induhub.modules.driver.collector_router import (
    catalog_router as collector_catalog_router,
)
from induhub.modules.driver.collector_router import (
    collector_ingest_router,
    collector_router,
)
from induhub.modules.driver.collector_router import (
    internal_router as collector_internal_router,
)
from induhub.modules.driver.collector_router import (
    tag_router as collector_tag_router,
)
from induhub.modules.driver.node_package_router import router as node_package_router
from induhub.modules.driver.router import instance_router as driver_instance_router
from induhub.modules.driver.router import router as driver_router
from induhub.modules.edge.agent_router import router as edge_agent_router
from induhub.modules.edge.router import router as edge_router
from induhub.modules.event.router import router as event_router
from induhub.modules.iam.api_key_router import router as api_key_router
from induhub.modules.iam.router import router as iam_router
from induhub.modules.ingest_router import router as ingest_router
from induhub.modules.ota.job_router import device_router as ota_device_router
from induhub.modules.ota.job_router import router as ota_job_router
from induhub.modules.ota.router import meta_router as ota_meta_router
from induhub.modules.ota.router import router as ota_router
from induhub.modules.overview.router import router as overview_router
from induhub.modules.point.router import router as point_router
from induhub.modules.product.model_router import router as model_router
from induhub.modules.product.router import router as product_router
from induhub.modules.quota.admin_router import router as quota_admin_router
from induhub.modules.quota.router import router as quota_router
from induhub.modules.report.router import router as report_router
from induhub.modules.rules.alarm_router import router as alarm_router
from induhub.modules.rules.channel_router import router as channel_router
from induhub.modules.rules.delivery_router import router as delivery_router
from induhub.modules.rules.models import Alarm
from induhub.modules.rules.ops_router import router as alarm_ops_router
from induhub.modules.rules.router import router as rules_router
from induhub.modules.shadow.router import router as shadow_router
from induhub.modules.site.router import router as site_router
from induhub.modules.sso.router import public_router as sso_public_router
from induhub.modules.sso.router import router as sso_router
from induhub.modules.system.router import router as system_router
from induhub.modules.telemetry.router import router as telemetry_router
from induhub.modules.tenant.router import router as tenant_router

logger = logging.getLogger(__name__)


def _route_template(scope: Scope) -> str:
    """Return the matched route template, never the raw request path.

    FastAPI keeps include-router prefixes (``/api/v1``) outside
    ``scope["route"].path`` and stores the fully qualified template on the
    effective route context, so prefer that when it is available.
    """
    fastapi_scope = scope.get("fastapi")
    if isinstance(fastapi_scope, dict):
        context = fastapi_scope.get("effective_route_context")
        effective = getattr(context, "path", None) or getattr(
            context, "path_format", None
        )
        if effective:
            return effective
    route = scope.get("route")
    return getattr(route, "path", "") or "unmatched"


class MetricsMiddleware:
    """Record request count and latency against the matched route template."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        if scope["type"] != "http" or scope["path"] == "/metrics":
            await self.app(scope, receive, send)
            return

        started = time.perf_counter()
        status_code = 500

        async def send_with_status(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_with_status)
        finally:
            metrics.observe_http(
                scope["method"],
                _route_template(scope),
                status_code,
                time.perf_counter() - started,
            )


def _refresh_scrape_gauges() -> None:
    """Refresh scrape-time gauges without ever failing the scrape itself."""
    try:
        with SessionLocal() as db:
            active = db.scalar(
                select(func.count(Alarm.id)).where(Alarm.status == "active")
            )
            metrics.set_active_alarms(int(active or 0))
    except Exception:
        # Keep the previous value; a scrape must not turn into a 500.
        logger.warning("metrics: active alarm count unavailable", exc_info=True)
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        metrics.set_db_up(True)
    except Exception:
        logger.warning("metrics: database probe failed", exc_info=True)
        metrics.set_db_up(False)


app = FastAPI(title=settings.app_name, version=settings.version)
install_error_handlers(app)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Trace-Id"],
)
app.add_middleware(AuditMiddleware)
app.add_middleware(MetricsMiddleware)
# Added last so it is the outermost user middleware: the trace id exists
# before error handlers and the audit middleware run, and every response
# (including error envelopes) carries the same X-Trace-Id.
app.add_middleware(TraceIdMiddleware)


@app.get("/metrics", include_in_schema=False)
def metrics_endpoint() -> Response:
    if not settings.metrics_enabled:
        raise HTTPException(status_code=404, detail="Not Found")
    _refresh_scrape_gauges()
    return Response(
        content=generate_latest(metrics.registry),
        media_type=CONTENT_TYPE_LATEST,
    )


app.include_router(system_router, prefix=settings.api_prefix)
app.include_router(approval_router, prefix=settings.api_prefix)
app.include_router(delivery_router, prefix=settings.api_prefix)
app.include_router(iam_router, prefix=settings.api_prefix)
app.include_router(api_key_router, prefix=settings.api_prefix)
app.include_router(audit_router, prefix=settings.api_prefix)
app.include_router(audit_platform_router, prefix=settings.api_prefix)
app.include_router(asset_router, prefix=settings.api_prefix)
app.include_router(asset_attribute_router, prefix=settings.api_prefix)
app.include_router(site_router, prefix=settings.api_prefix)
app.include_router(demo_router, prefix=settings.api_prefix)
app.include_router(sso_router, prefix=settings.api_prefix)
app.include_router(sso_public_router, prefix=settings.api_prefix)
app.include_router(product_router, prefix=settings.api_prefix)
app.include_router(model_router, prefix=settings.api_prefix)
app.include_router(device_router, prefix=settings.api_prefix)
app.include_router(device_certificate_router, prefix=settings.api_prefix)
app.include_router(device_tag_router, prefix=settings.api_prefix)
app.include_router(device_group_router, prefix=settings.api_prefix)
app.include_router(device_package_router, prefix=settings.api_prefix)
app.include_router(driver_router, prefix=settings.api_prefix)
app.include_router(driver_instance_router, prefix=settings.api_prefix)
app.include_router(node_package_router, prefix=settings.api_prefix)
app.include_router(driver_channel_router, prefix=settings.api_prefix)
app.include_router(collector_catalog_router, prefix=settings.api_prefix)
app.include_router(collector_tag_router, prefix=settings.api_prefix)
app.include_router(collector_router, prefix=settings.api_prefix)
app.include_router(collector_ingest_router, prefix=settings.api_prefix)
app.include_router(collector_internal_router, prefix=settings.api_prefix)
app.include_router(edge_router, prefix=settings.api_prefix)
app.include_router(edge_agent_router, prefix=settings.api_prefix)
app.include_router(command_device_router, prefix=settings.api_prefix)
app.include_router(command_router, prefix=settings.api_prefix)
app.include_router(dashboard_router, prefix=settings.api_prefix)
app.include_router(dashboard_public_router, prefix=settings.api_prefix)
app.include_router(event_router, prefix=settings.api_prefix)
app.include_router(shadow_router, prefix=settings.api_prefix)
app.include_router(point_router, prefix=settings.api_prefix)
app.include_router(telemetry_router, prefix=settings.api_prefix)
app.include_router(ingest_router, prefix=settings.api_prefix)
app.include_router(rules_router, prefix=settings.api_prefix)
app.include_router(alarm_router, prefix=settings.api_prefix)
app.include_router(channel_router, prefix=settings.api_prefix)
app.include_router(alarm_ops_router, prefix=settings.api_prefix)
app.include_router(overview_router, prefix=settings.api_prefix)
app.include_router(ota_router, prefix=settings.api_prefix)
app.include_router(ota_meta_router, prefix=settings.api_prefix)
app.include_router(ota_job_router, prefix=settings.api_prefix)
app.include_router(ota_device_router, prefix=settings.api_prefix)
app.include_router(tenant_router, prefix=settings.api_prefix)
app.include_router(quota_router, prefix=settings.api_prefix)
app.include_router(report_router, prefix=settings.api_prefix)
app.include_router(quota_admin_router, prefix=settings.api_prefix)
