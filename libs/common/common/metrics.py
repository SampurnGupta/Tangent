"""Service metrics tracker for FastAPI microservices."""

import os
import time
from datetime import datetime, timezone
from typing import Any

import psutil


class ServiceMetricsTracker:
    """In-memory metrics and container/process instance accumulator for microservice monitoring."""

    def __init__(self, service_name: str, memory_limit_mb: float = 512.0) -> None:
        self.service_name = service_name
        self.memory_limit_mb = memory_limit_mb
        self.start_time = time.time()
        self.requests_total = 0
        self.errors_total = 0
        self.total_latency_ms = 0.0
        self.bytes_transferred_total = 0
        self.custom_metrics: dict[str, Any] = {}
        self._process = psutil.Process(os.getpid())
        # Prime non-blocking CPU percent measurement
        try:
            self._process.cpu_percent(interval=None)
        except Exception:
            pass

    def record_request(
        self, latency_ms: float, is_error: bool = False, bytes_transferred: int = 0
    ) -> None:
        """Record request completion, latency, and payload transfer bytes."""
        self.requests_total += 1
        self.total_latency_ms += latency_ms
        if bytes_transferred > 0:
            self.bytes_transferred_total += bytes_transferred
        if is_error:
            self.errors_total += 1

    def set_custom_metric(self, key: str, value: Any) -> None:
        """Set a domain-specific metric value."""
        self.custom_metrics[key] = value

    def increment_custom_metric(self, key: str, amount: int = 1) -> None:
        """Increment a domain-specific integer metric."""
        self.custom_metrics[key] = self.custom_metrics.get(key, 0) + amount

    def get_instance_stats(self) -> dict[str, float]:
        """Collect lightweight process-level CPU and memory telemetry without OS agents."""
        memory_rss_mb = 0.0
        cpu_percent = 0.0
        try:
            mem_info = self._process.memory_info()
            memory_rss_mb = round(mem_info.rss / (1024.0 * 1024.0), 2)
            cpu_percent = round(float(self._process.cpu_percent(interval=None)), 2)
        except Exception:
            pass

        memory_pct = (
            round((memory_rss_mb / self.memory_limit_mb) * 100.0, 2)
            if self.memory_limit_mb > 0
            else 0.0
        )
        return {
            "memory_rss_mb": memory_rss_mb,
            "memory_limit_mb": self.memory_limit_mb,
            "memory_pct": memory_pct,
            "cpu_percent": cpu_percent,
        }

    def get_summary(self) -> dict[str, Any]:
        """Return standardized JSON metrics snapshot including instance resource telemetry."""
        uptime = round(time.time() - self.start_time, 2)
        avg_latency = (
            round(self.total_latency_ms / self.requests_total, 2)
            if self.requests_total > 0
            else 0.0
        )
        payload_kb = round(self.bytes_transferred_total / 1024.0, 2)
        error_rate_pct = (
            round((self.errors_total / self.requests_total) * 100.0, 2)
            if self.requests_total > 0
            else 0.0
        )
        active_availability_pct = round(100.0 - error_rate_pct, 2)
        instance_stats = self.get_instance_stats()

        return {
            "service": self.service_name,
            "status": "healthy",
            "uptime_seconds": uptime,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "requests_total": self.requests_total,
            "errors_total": self.errors_total,
            "error_rate_pct": error_rate_pct,
            "active_availability_pct": active_availability_pct,
            "avg_latency_ms": avg_latency,
            "bytes_transferred_total": self.bytes_transferred_total,
            "payload_transfer_kb": payload_kb,
            **instance_stats,
            **self.custom_metrics,
        }
