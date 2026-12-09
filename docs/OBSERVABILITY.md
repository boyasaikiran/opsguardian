# OpsGuardian Observability Reference

This document maps every metric requirement from the project spec to
either (a) a metric we expose, or (b) a PromQL query computed from
existing metrics. Not every requirement needs its own metric -- knowing
which is which is itself an interview-relevant skill.

## Metrics exposed at `/metrics`

| Metric | Type | Labels | What it measures |
|---|---|---|---|
| `http_requests_total` | Counter | `method`, `path`, `status_code` | Every HTTP request, ever, broken down by outcome |
| `http_request_duration_seconds` | Histogram | `method`, `path` | Request latency distribution (enables percentiles) |
| `http_requests_in_progress` | Gauge | none | Requests currently being handled (concurrency) |
| `db_query_duration_seconds` | Histogram | `operation` | Time spent in specific DB operations |
| `payment_failures_total` | Counter | none | Total failed payment attempts |
| `active_incidents` | Gauge | `severity` | Incidents not yet resolved, wired up in Phase 7 |
| `db_pool_size` | Gauge | none | Configured max size of the SQLAlchemy connection pool |
| `db_pool_connections_in_use` | Gauge | none | Connections currently checked out (pool saturation) |

## Spec requirement -> how it's actually computed

**Request count** -> `http_requests_total` directly, or rate over time:
```promql
sum(rate(http_requests_total[5m]))
```

**Request latency (p50/p95/p99)** -> derived from the histogram, NOT a
separate metric per percentile (that would be wrong -- percentiles can't
be averaged or pre-computed per-request, they have to be computed from
the bucketed distribution):
```promql
histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket[5m])) by (le))
```

**Error rate** -> NOT a separate counter. It's the ratio of 5xx responses
to total responses, computed at query time:
```promql
sum(rate(http_requests_total{status_code=~"5.."}[5m]))
/
sum(rate(http_requests_total[5m]))
```
Why not store "error rate" as its own metric? Because it's a ratio of two
already-tracked counters -- storing it separately would be redundant data
that could drift from the source counters (the same "don't duplicate
derivable data" principle from the DB schema in Phase 3).

**Success ratio** -> the inverse of error rate, same reasoning:
```promql
sum(rate(http_requests_total{status_code=~"2.."}[5m]))
/
sum(rate(http_requests_total[5m]))
```

**Active users** -> we do NOT have real user accounts/sessions in this
project (there's no auth), so a literal "active users" metric would be
fabricated data -- and the whole point of this project is that everything
on the resume is genuinely implemented. `http_requests_in_progress` is
the honest analog: concurrent in-flight requests. If auth is added later,
this gets replaced with a real active-session gauge.

**Database latency** -> `db_query_duration_seconds` histogram, queried
the same way as HTTP latency:
```promql
histogram_quantile(0.95, sum(rate(db_query_duration_seconds_bucket[5m])) by (le, operation))
```

**Failed requests** -> `http_requests_total{status_code=~"4..|5.."}`

**MTTR (mean time to resolve)** -> NOT a Prometheus metric at all. It's
computed from Postgres, from `incidents.resolved_at - incidents.detected_at`
(see Phase 3 schema notes on why this is derived, never stored). Grafana
will use its Postgres datasource for this panel, not Prometheus.

**DB connection saturation** -> ratio of in-use to max pool size, an
early warning before an actual "too many connections" outage:
```promql
db_pool_connections_in_use / db_pool_size
```

## Cardinality note (a real production gotcha)

`http_requests_total` and `http_request_duration_seconds` label by `path`
using the FastAPI **route template** (`/orders/{order_id}`), not the raw
URL (`/orders/abc-123`). If we labeled by raw path, every unique order ID
would create a brand-new time series forever -- this is called a
"cardinality explosion" and is a genuine, common cause of Prometheus
running out of memory in production. See `app/core/middleware.py` for
where this is handled.
