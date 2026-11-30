"""Middleware for request-ID propagation, metrics tracking, and error handling."""

import asyncio
import time
import uuid
from typing import Any, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from common.grafana_push import GrafanaCloudPusher
from common.logging import set_request_id
from common.metrics import ServiceMetricsTracker
from common.redis_client import TangentRedisClient


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Ensure every HTTP request has an X-Request-ID header and context variable."""

    HEADER_NAME = "X-Request-ID"

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        req_id = request.headers.get(self.HEADER_NAME)
        if not req_id:
            req_id = f"req-{uuid.uuid4().hex[:12]}"

        # Bind to logging context
        set_request_id(req_id)
        request.state.request_id = req_id

        response = await call_next(request)
        response.headers[self.HEADER_NAME] = req_id
        return response


class ServiceMetricsMiddleware(BaseHTTPMiddleware):
    """Automatically record request latency, 5xx errors, and payload bytes."""

    def __init__(
        self,
        app: Any,
        tracker: ServiceMetricsTracker,
        exclude_paths: tuple[str, ...] = ("/metrics",),
        pusher: GrafanaCloudPusher | None = None,
        redis_client: TangentRedisClient | None = None,
        service_id: str | None = None,
        redis_sync_interval_seconds: float = 15.0,
    ) -> None:
        super().__init__(app)
        self.tracker = tracker
        self.exclude_paths = exclude_paths
        self.pusher = pusher
        self.redis_client = redis_client
        self.service_id = service_id
        self.redis_sync_interval_seconds = redis_sync_interval_seconds
        self._last_redis_sync_ts: float = 0.0
        self._bg_tasks: set[asyncio.Task[Any]] = set()

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        if request.url.path in self.exclude_paths:
            return await call_next(request)

        start = time.perf_counter()
        is_error = False
        response: Response | None = None
        try:
            resp = await call_next(request)
            response = resp
            is_error = resp.status_code >= 500
            return resp
        except Exception:
            is_error = True
            raise
        finally:
            latency_ms = (time.perf_counter() - start) * 1000.0
            bytes_transferred = 0
            if response is not None:
                cl = response.headers.get("content-length")
                if cl and cl.isdigit():
                    bytes_transferred = int(cl)
            req_cl = request.headers.get("content-length")
            if req_cl and req_cl.isdigit():
                bytes_transferred += int(req_cl)
            self.tracker.record_request(
                latency_ms=latency_ms,
                is_error=is_error,
                bytes_transferred=bytes_transferred,
            )
            summary = self.tracker.get_summary()
            if self.pusher is not None:
                self.pusher.schedule_push(summary)
            if (
                self.redis_client is not None
                and self.service_id is not None
                and (time.monotonic() - self._last_redis_sync_ts)
                >= self.redis_sync_interval_seconds
            ):
                self._last_redis_sync_ts = time.monotonic()
                try:
                    loop = asyncio.get_running_loop()
                    task = loop.create_task(
                        self.redis_client.record_service_metric(self.service_id, summary)
                    )
                    self._bg_tasks.add(task)
                    task.add_done_callback(self._bg_tasks.discard)
                except RuntimeError:
                    pass
