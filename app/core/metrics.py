"""
Prometheus metrics.

Metric types explained (you'll be asked "what's the difference between a
Counter, a Gauge, and a Histogram" in interviews):

- Counter: a number that only ever goes UP (resets to 0 only on restart).
  Good for: total requests, total errors.
- Gauge: a number that can go up AND down.
  Good for: requests currently in flight, active DB connections.
- Histogram: buckets observations (e.g. request latency) so you can later
  compute percentiles (p50, p95, p99) in PromQL. This is how you answer
  "is our p99 latency degrading?" instead of just an average, which hides
  outliers.
"""
from prometheus_client import Counter, Histogram, Gauge

http_requests_total = Counter(
    "http_requests_total",
    "Total number of HTTP requests",
    ["method", "path", "status_code"],
)

http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "path"],
)

http_requests_in_progress = Gauge(
    "http_requests_in_progress",
    "Number of HTTP requests currently being processed",
)

db_query_duration_seconds = Histogram(
    "db_query_duration_seconds",
    "Database query latency in seconds",
    ["operation"],
)

payment_failures_total = Counter(
    "payment_failures_total",
    "Total number of failed payment attempts",
)

# Wired up in Phase 7 when the incident API exists: incremented when an
# incident is created (status=open), decremented when it's resolved.
# Labeled by severity so Grafana can break down "how many open SEV1s
# right now" separately from lower-severity noise.
active_incidents = Gauge(
    "active_incidents",
    "Number of incidents not yet resolved",
    ["severity"],
)

# DB connection pool health. A pool that's constantly near its max size
# is an early warning sign of a leak or of the app needing a bigger pool
# -- catching that here, in a gauge, beats discovering it as a
# "PostgreSQL: too many connections" outage at 2am.
db_pool_size = Gauge(
    "db_pool_size",
    "Configured maximum size of the SQLAlchemy connection pool",
)

db_pool_connections_in_use = Gauge(
    "db_pool_connections_in_use",
    "Number of connections currently checked out from the pool",
)

# SIMULATED metric for Phase 6's "disk almost full" scenario. A real
# deployment would get this from node_exporter (an actual OS-level
# metric), not from the application itself -- an app has no legitimate
# way to know real disk usage of its host. This gauge exists purely so
# the failure-simulation scenario has something to show on a dashboard.
disk_usage_percent_simulated = Gauge(
    "disk_usage_percent_simulated",
    "SIMULATED disk usage percentage for the failure-simulation scenario only "
    "-- not a real OS metric, see chaos.py",
)
