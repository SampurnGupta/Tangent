"""Unit tests for ServiceMetricsTracker and ServiceMetricsMiddleware."""

import pytest
from common.metrics import ServiceMetricsTracker
from common.middleware import ServiceMetricsMiddleware
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient


def test_instance_stats_and_active_availability():
    """Verify ServiceMetricsTracker reports psutil stats and active-window availability."""
    tracker = ServiceMetricsTracker("tangent-test-svc", memory_limit_mb=512.0)

    # Initially 100% active availability, 0 errors
    summary_init = tracker.get_summary()
    assert summary_init["service"] == "tangent-test-svc"
    assert summary_init["memory_rss_mb"] > 0
    assert summary_init["memory_limit_mb"] == 512.0
    assert summary_init["memory_pct"] > 0
    assert summary_init["cpu_percent"] >= 0.0
    assert summary_init["active_availability_pct"] == 100.0
    assert summary_init["error_rate_pct"] == 0.0

    # Record 3 successful requests and 1 error -> 75% availability, 25% error rate
    tracker.record_request(10.0, is_error=False, bytes_transferred=512)
    tracker.record_request(20.0, is_error=False, bytes_transferred=512)
    tracker.record_request(30.0, is_error=False, bytes_transferred=1024)
    tracker.record_request(40.0, is_error=True, bytes_transferred=0)

    summary = tracker.get_summary()
    assert summary["requests_total"] == 4
    assert summary["errors_total"] == 1
    assert summary["error_rate_pct"] == 25.0
    assert summary["active_availability_pct"] == 75.0
    assert summary["avg_latency_ms"] == 25.0
    assert summary["payload_transfer_kb"] == 2.0


@pytest.mark.asyncio
async def test_service_metrics_middleware():
    """Verify middleware records requests/errors and excludes /metrics from self-counting."""
    app = FastAPI()
    tracker = ServiceMetricsTracker("tangent-mw-test")
    app.add_middleware(ServiceMetricsMiddleware, tracker=tracker)

    @app.get("/ping")
    async def ping():
        return {"ok": True}

    @app.get("/metrics")
    async def metrics():
        return tracker.get_summary()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r1 = await client.get("/ping")
        assert r1.status_code == 200
        r2 = await client.get("/ping")
        assert r2.status_code == 200

        m = await client.get("/metrics")
        assert m.status_code == 200
        data = m.json()
        assert data["requests_total"] == 2
        assert data["errors_total"] == 0
        assert data["active_availability_pct"] == 100.0
        assert data["memory_rss_mb"] > 0
