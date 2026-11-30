"""Non-blocking push-on-wake metrics client for Grafana Cloud (Influx Line Protocol)."""

import asyncio
import os
import time
from typing import Any

import httpx

from common.logging import get_logger

logger = get_logger("tangent-grafana-push")


def _escape_tag(val: str) -> str:
    return val.replace("\\", "\\\\").replace(",", "\\,").replace("=", "\\=").replace(" ", "\\ ")


class GrafanaCloudPusher:
    """Throttled async metrics pusher targeting Grafana Cloud Influx/Prometheus endpoint.

    Designed for scale-to-zero PaaS containers (e.g. Render Free Tier): pushes snapshots
    only when containers wake up or handle live traffic, avoiding external polling that
    would exhaust monthly instance-hour quotas.
    """

    def __init__(
        self,
        url: str | None = None,
        user_id: str | None = None,
        api_key: str | None = None,
        app_env: str | None = None,
        min_interval_seconds: float = 60.0,
    ) -> None:
        self.url = (url if url is not None else os.getenv("GRAFANA_METRICS_URL", "")).strip()
        self.user_id = (
            user_id if user_id is not None else os.getenv("GRAFANA_USER_ID", "")
        ).strip()
        self.api_key = (
            api_key if api_key is not None else os.getenv("GRAFANA_API_KEY", "")
        ).strip()
        self.app_env = (
            app_env if app_env is not None else os.getenv("APP_ENV", "production")
        ).strip() or "production"
        self.min_interval_seconds = min_interval_seconds
        self._last_push_ts: float = 0.0
        self._pending_tasks: set[asyncio.Task[bool]] = set()

    @property
    def is_configured(self) -> bool:
        return bool(self.url and self.user_id and self.api_key)

    def _should_push(self, force: bool = False) -> bool:
        if not self.is_configured:
            return False
        if force:
            return True
        return (time.monotonic() - self._last_push_ts) >= self.min_interval_seconds

    def format_influx_line(self, summary: dict[str, Any]) -> str:
        """Format a ServiceMetricsTracker summary dict into Influx Line Protocol."""
        service = _escape_tag(str(summary.get("service", "tangent-service")))
        env = _escape_tag(self.app_env)

        fields = [
            f"memory_rss_mb={float(summary.get('memory_rss_mb', 0.0))}",
            f"memory_limit_mb={float(summary.get('memory_limit_mb', 512.0))}",
            f"memory_pct={float(summary.get('memory_pct', 0.0))}",
            f"cpu_percent={float(summary.get('cpu_percent', 0.0))}",
            f"requests_total={int(summary.get('requests_total', 0))}i",
            f"errors_total={int(summary.get('errors_total', 0))}i",
            f"error_rate_pct={float(summary.get('error_rate_pct', 0.0))}",
            f"active_availability_pct={float(summary.get('active_availability_pct', 100.0))}",
            f"avg_latency_ms={float(summary.get('avg_latency_ms', 0.0))}",
            f"payload_transfer_kb={float(summary.get('payload_transfer_kb', 0.0))}",
            f"uptime_seconds={float(summary.get('uptime_seconds', 0.0))}",
        ]
        ts_ns = time.time_ns()
        return f"tangent_instance,service={service},env={env} {','.join(fields)} {ts_ns}"

    async def push_snapshot(self, summary: dict[str, Any], force: bool = False) -> bool:
        """Push a metrics snapshot to Grafana Cloud. Never raises on network failure."""
        if not self._should_push(force=force):
            return False

        self._last_push_ts = time.monotonic()
        line = self.format_influx_line(summary)
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.post(
                    self.url,
                    auth=(self.user_id, self.api_key),
                    headers={"Content-Type": "text/plain; charset=utf-8"},
                    content=line,
                )
            if resp.status_code in (200, 204):
                return True
            logger.warning(
                "Grafana Cloud push returned HTTP %s: %s",
                resp.status_code,
                resp.text[:200],
            )
            return False
        except Exception as exc:
            logger.warning("Grafana Cloud push failed: %s", exc)
            return False

    def schedule_push(self, summary: dict[str, Any], force: bool = False) -> None:
        """Schedule a non-blocking background push if configured and not throttled."""
        if not self._should_push(force=force):
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        task = loop.create_task(self.push_snapshot(summary, force=force))
        self._pending_tasks.add(task)
        task.add_done_callback(self._pending_tasks.discard)
