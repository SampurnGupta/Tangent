# ADR 0004 — In-Process Instance Telemetry & Push-on-Wake Grafana Cloud Monitoring

**Status:** Accepted  
**Date:** 2026-11-30  
**Context:** Implementing container-level CPU, memory, latency, and availability monitoring for hosted microservices without OS-level agents or 24/7 pull scraping.

---

## 1. Context & Problem Statement

Traditional infrastructure monitors (such as Nagios with NRPE/NCPA or Prometheus pull scrapers) assume either:
1. OS-level daemon access inside the host VM, or
2. Always-on containers that can be polled every 15–60 seconds.

On free-tier PaaS containers, OS-level agent installation is unavailable and continuous external polling keeps idle containers awake indefinitely. We needed a clean monitoring workaround to capture real container resource usage and historical trends while remaining on the free tier.

---

## 2. Decision: In-Process `psutil` + Push-on-Wake to Grafana Cloud

1. **In-Process Resource Telemetry (`psutil`):**
   - `ServiceMetricsTracker` in `libs/common/common/metrics.py` reads `memory_rss_mb`, `memory_pct` (against the 512 MB container limit), and `cpu_percent` directly from the running Python process.
   - `ServiceMetricsMiddleware` records per-request latency, payload transfer bytes, and 5xx errors, computing **Active-Window Availability (%)** (`100 - error_rate_pct`).

2. **Push-on-Wake via Influx Line Protocol (`GrafanaCloudPusher`):**
   - Instead of external scraping, each hosted service pushes a lightweight UTF-8 Influx Line Protocol snapshot (`tangent_instance`) to Grafana Cloud (`/api/v1/push/influx/write`) on startup (`lifespan`) and throttled active traffic (at most once per 60 seconds).
   - Grafana Cloud retains 14 days of time-series history, preserving last-awake snapshots and historical averages (`avg_over_time`) even when containers sleep.

3. **Unified Redis Sync for Tangent Observatory:**
   - `ServiceMetricsMiddleware` also syncs throttled snapshots (every 15s) to Redis (`service:metrics:<id>`), surfaced via `GET /api/v1/observatory/instances` in the Observatory *Microservices* sub-dashboard.

---

## 3. Trade-offs

- **Pros:** Zero external polling overhead, zero extra monitoring VMs, no OS agent dependencies, and full 14-day historical graphing + alerting in Grafana Cloud.
- **Cons:** Metrics are emitted only during active windows rather than at fixed 15s intervals during idle periods, which is intentionally aligned with scale-to-zero container lifecycles.
