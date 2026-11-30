"""Unit tests for GrafanaCloudPusher (Influx Line Protocol + throttling)."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from common.grafana_push import GrafanaCloudPusher


def test_grafana_pusher_unconfigured_noop():
    """Verify pusher is disabled when credentials are missing."""
    pusher = GrafanaCloudPusher(url="", user_id="", api_key="")
    assert pusher.is_configured is False
    assert pusher._should_push(force=True) is False


def test_grafana_influx_line_formatting():
    """Verify Influx Line Protocol output includes all instance and availability metrics."""
    pusher = GrafanaCloudPusher(
        url="https://influx-prod-01.grafana.net/api/v1/push/influx/write",
        user_id="12345",
        api_key="glc_test_key",  # pragma: allowlist secret
        app_env="production",
    )
    line = pusher.format_influx_line(
        {
            "service": "tangent-persona-macro",
            "memory_rss_mb": 142.5,
            "memory_limit_mb": 512.0,
            "memory_pct": 27.83,
            "cpu_percent": 3.4,
            "requests_total": 12,
            "errors_total": 0,
            "error_rate_pct": 0.0,
            "active_availability_pct": 100.0,
            "avg_latency_ms": 215.4,
            "payload_transfer_kb": 18.2,
            "uptime_seconds": 95.1,
        }
    )
    assert line.startswith("tangent_instance,service=tangent-persona-macro,env=production ")
    assert "memory_rss_mb=142.5" in line
    assert "requests_total=12i" in line
    assert "errors_total=0i" in line
    assert "active_availability_pct=100.0" in line


@pytest.mark.asyncio
async def test_grafana_push_snapshot_and_throttling():
    """Verify HTTP push succeeds with Basic Auth and obeys min_interval_seconds throttle."""
    pusher = GrafanaCloudPusher(
        url="https://influx-prod-01.grafana.net/api/v1/push/influx/write",
        user_id="12345",
        api_key="glc_test_key",  # pragma: allowlist secret
        min_interval_seconds=60.0,
    )
    summary = {"service": "tangent-observatory", "requests_total": 5, "errors_total": 0}

    mock_resp = MagicMock()
    mock_resp.status_code = 204
    mock_client = AsyncMock()
    mock_client.post = AsyncMock(return_value=mock_resp)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)

    with patch("common.grafana_push.httpx.AsyncClient", return_value=mock_client):
        # First push succeeds
        ok1 = await pusher.push_snapshot(summary)
        assert ok1 is True
        assert mock_client.post.call_count == 1

        # Second immediate non-forced push is throttled
        ok2 = await pusher.push_snapshot(summary)
        assert ok2 is False
        assert mock_client.post.call_count == 1

        # Forced push bypasses throttle
        ok3 = await pusher.push_snapshot(summary, force=True)
        assert ok3 is True
        assert mock_client.post.call_count == 2
