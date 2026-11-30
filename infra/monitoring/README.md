# Tangent Cloud Monitoring Setup (Grafana Cloud Free Tier)

Tangent uses a **Push-on-Wake** telemetry architecture for its 4 live Render Free-Tier microservices (`tangent-persona-macro`, `tangent-persona-growth`, `tangent-persona-risk`, `tangent-observatory`).

Because each service pushes snapshots only when it wakes up or handles live traffic (throttled to max 1 push per 60 seconds), **zero external polling** is required—preserving Render's 750 free instance hours/month while retaining **14 days of historical averages and last-awake snapshots** in Grafana Cloud.

---

## 1. Get Your Grafana Cloud Free Credentials

1. Sign up for **Grafana Cloud Free** (10,000 metrics series, 14-day retention).
2. Open your Grafana Cloud Portal → **Connections** → **Add new connection** → search **InfluxDB** (or go to your **Prometheus / Metrics** details card).
3. Copy the **Influx Line Protocol Push** details:
   - **`GRAFANA_METRICS_URL`**: e.g. `https://influx-prod-xx-prod-xx.grafana.net/api/v1/push/influx/write`
   - **`GRAFANA_USER_ID`**: Your numeric Grafana Cloud Metrics User ID (e.g. `1234567`)
   - **`GRAFANA_API_KEY`**: A Grafana Cloud Access Policy token with `metrics:write` scope (`glc_...`)

---

## 2. Add Environment Variables on Render

In the Render Dashboard, add the following 3 environment variables to all 4 live services (`tangent-persona-macro`, `tangent-persona-growth`, `tangent-persona-risk`, `tangent-observatory`):

```env
GRAFANA_METRICS_URL=https://influx-prod-xx-prod-xx.grafana.net/api/v1/push/influx/write
GRAFANA_USER_ID=your_numeric_user_id
GRAFANA_API_KEY=glc_your_metrics_write_token
```

*(They are already declared in [`infra/deploy/render.yaml`](../deploy/render.yaml).)*

---

## 3. Import the Dashboard (1 Click)

1. Open your Grafana Cloud instance → **Dashboards** → **New** → **Import**.
2. Upload [`tangent-render-dashboard.json`](./grafana/tangent-render-dashboard.json).
3. Select your Grafana Cloud Prometheus datasource (`grafanacloud-<stack>-prom`).
4. Click **Import**.

The dashboard displays:
- **Active-Window Availability (%)**: Request success rate during active windows (`100%` when zero 5xx errors occur).
- **Container Memory RSS (MB vs 512 MB cap)** and **Process CPU (%)** per microservice.
- **Last Awake Snapshot & 14-Day Historical Averages** table (remains populated even when Render containers sleep).

---

## 4. Recommended Free Alert Rules

In Grafana Cloud → **Alerting** → **Alert rules**:
1. **Render Memory OOM Warning:** `last_over_time(tangent_instance_memory_rss_mb[15m]) > 430` (warns before hitting Render Free's 512 MB limit).
2. **Active-Window Error Spike:** `last_over_time(tangent_instance_active_availability_pct[15m]) < 99` (alerts if any 5xx errors occur).
