"""
One-off generator for the three Grafana dashboards. Run once to produce
the JSON files under grafana/dashboards/ -- not part of the running app,
just how these were built (kept here so the panel definitions and their
PromQL/SQL are easy to review and modify later, instead of hand-editing
dense JSON directly).
"""
import json

PROM = {"type": "prometheus", "uid": "prometheus"}
PG = {"type": "postgres", "uid": "postgres"}


def stat_panel(id_, title, datasource, target, x, y, w=6, h=6, unit="short", decimals=2):
    return {
        "id": id_,
        "type": "stat",
        "title": title,
        "datasource": datasource,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "fieldConfig": {"defaults": {"unit": unit, "decimals": decimals}, "overrides": []},
        "targets": [target],
    }


def timeseries_panel(id_, title, datasource, targets, x, y, w=12, h=8, unit="short"):
    return {
        "id": id_,
        "type": "timeseries",
        "title": title,
        "datasource": datasource,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "fieldConfig": {"defaults": {"unit": unit}, "overrides": []},
        "targets": targets,
    }


def piechart_panel(id_, title, datasource, target, x, y, w=8, h=8):
    return {
        "id": id_,
        "type": "piechart",
        "title": title,
        "datasource": datasource,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": [target],
    }


def table_panel(id_, title, datasource, target, x, y, w=24, h=8):
    return {
        "id": id_,
        "type": "table",
        "title": title,
        "datasource": datasource,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": [target],
    }


def dashboard(title, uid, panels):
    return {
        "id": None,
        "uid": uid,
        "title": title,
        "tags": ["opsguardian"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 1,
        "refresh": "10s",
        "time": {"from": "now-6h", "to": "now"},
        "panels": panels,
    }


# ---------------------------------------------------------------------
# 1. Executive Dashboard: uptime, requests/min, error %, latency
# ---------------------------------------------------------------------
executive = dashboard(
    "OpsGuardian - Executive Overview",
    "opsguardian-executive",
    [
        stat_panel(
            1, "Uptime (1h avg)", PROM,
            {"expr": 'avg_over_time(up{job="opsguardian-api"}[1h]) * 100', "refId": "A"},
            x=0, y=0, unit="percent",
        ),
        stat_panel(
            2, "Requests / min", PROM,
            {"expr": "sum(rate(http_requests_total[5m])) * 60", "refId": "A"},
            x=6, y=0, unit="short",
        ),
        stat_panel(
            3, "Error Rate", PROM,
            {
                "expr": (
                    'sum(rate(http_requests_total{status_code=~"5.."}[5m])) '
                    "/ sum(rate(http_requests_total[5m])) * 100"
                ),
                "refId": "A",
            },
            x=12, y=0, unit="percent",
        ),
        stat_panel(
            4, "p95 Latency", PROM,
            {
                "expr": (
                    "histogram_quantile(0.95, "
                    "sum(rate(http_request_duration_seconds_bucket[5m])) by (le))"
                ),
                "refId": "A",
            },
            x=18, y=0, unit="s",
        ),
        timeseries_panel(
            5, "Request Rate Over Time", PROM,
            [{"expr": "sum(rate(http_requests_total[5m]))", "refId": "A", "legendFormat": "req/s"}],
            x=0, y=6, w=24, h=8, unit="reqps",
        ),
    ],
)

# ---------------------------------------------------------------------
# 2. API Dashboard: endpoint latency, response codes, throughput
# ---------------------------------------------------------------------
api_dashboard = dashboard(
    "OpsGuardian - API Detail",
    "opsguardian-api",
    [
        timeseries_panel(
            1, "p95 Latency by Endpoint", PROM,
            [{
                "expr": (
                    "histogram_quantile(0.95, "
                    "sum(rate(http_request_duration_seconds_bucket[5m])) by (le, path))"
                ),
                "refId": "A",
                "legendFormat": "{{path}}",
            }],
            x=0, y=0, w=12, h=8, unit="s",
        ),
        timeseries_panel(
            2, "Throughput by Endpoint", PROM,
            [{
                "expr": "sum(rate(http_requests_total[5m])) by (path)",
                "refId": "A",
                "legendFormat": "{{path}}",
            }],
            x=12, y=0, w=12, h=8, unit="reqps",
        ),
        piechart_panel(
            3, "Response Code Breakdown (5m)", PROM,
            {
                "expr": "sum(increase(http_requests_total[5m])) by (status_code)",
                "refId": "A",
                "legendFormat": "{{status_code}}",
            },
            x=0, y=8, w=12, h=8,
        ),
        timeseries_panel(
            4, "In-Flight Requests", PROM,
            [{"expr": "http_requests_in_progress", "refId": "A", "legendFormat": "in-flight"}],
            x=12, y=8, w=12, h=8, unit="short",
        ),
    ],
)

# ---------------------------------------------------------------------
# 3. Incident Dashboard: open incidents, MTTR, severity, recovery timeline
#    NOTE: these panels query Postgres directly, not Prometheus -- see
#    docs/OBSERVABILITY.md for why. They will show real data once Phase 7
#    (incident API) is wiring rows into these tables.
# ---------------------------------------------------------------------
incident_dashboard = dashboard(
    "OpsGuardian - Incident Management",
    "opsguardian-incidents",
    [
        stat_panel(
            1, "Open Incidents", PG,
            {
                "rawSql": "SELECT count(*) AS value FROM incidents WHERE status != 'resolved'",
                "format": "table",
                "refId": "A",
            },
            x=0, y=0, unit="short",
        ),
        stat_panel(
            2, "Mean Time To Resolve (MTTR)", PG,
            {
                "rawSql": (
                    "SELECT AVG(EXTRACT(EPOCH FROM (resolved_at - detected_at))) AS value "
                    "FROM incidents WHERE resolved_at IS NOT NULL"
                ),
                "format": "table",
                "refId": "A",
            },
            x=6, y=0, unit="s",
        ),
        piechart_panel(
            3, "Incidents by Severity", PG,
            {
                "rawSql": "SELECT severity, count(*) AS value FROM incidents GROUP BY severity",
                "format": "table",
                "refId": "A",
            },
            x=0, y=6, w=8, h=8,
        ),
        piechart_panel(
            4, "Incidents by Service", PG,
            {
                "rawSql": "SELECT service, count(*) AS value FROM incidents GROUP BY service",
                "format": "table",
                "refId": "A",
            },
            x=8, y=6, w=8, h=8,
        ),
        table_panel(
            5, "Recent Recovery Actions", PG,
            {
                "rawSql": (
                    "SELECT performed_at, incident_id, action, outcome, performed_by "
                    "FROM recovery_events ORDER BY performed_at DESC LIMIT 50"
                ),
                "format": "table",
                "refId": "A",
            },
            x=0, y=14, w=24, h=8,
        ),
    ],
)


if __name__ == "__main__":
    out_dir = "grafana/dashboards"
    files = {
        "executive-dashboard.json": executive,
        "api-dashboard.json": api_dashboard,
        "incident-dashboard.json": incident_dashboard,
    }
    for filename, data in files.items():
        path = f"{out_dir}/{filename}"
        with open(path, "w") as f:
            json.dump(data, f, indent=2)
        # Validate it round-trips as JSON
        with open(path) as f:
            json.load(f)
        print(f"wrote + validated {path}")
