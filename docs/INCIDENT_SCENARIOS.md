# OpsGuardian — Incident Scenarios (Phase 6)

Every scenario below is genuinely triggerable via the `/chaos` API (see
`app/routers/chaos.py`), not just described. Trigger it, then look at
the logs, `/metrics`, and the Grafana dashboards from Phase 4/5 to see
the real behavior. `docs/RUNBOOK_*.md` (Phase 8) will turn the top three
of these into formal SOPs.

---

## 1. Database Unavailable
**Trigger:** `POST /chaos/db-unavailable {"enable": true}`
- **Symptoms:** every DB-backed endpoint (`/orders`, `/payments`) returns `503`
- **Logs:** `{"level": "ERROR", "message": "database_unavailable", "path": "/orders"}`
- **Metrics:** `http_requests_total{status_code="503"}` climbs; `/health/ready` reports `"database": "unreachable"`
- **Dashboard:** Executive error-rate panel spikes; API dashboard shows the affected endpoint's throughput unchanged but its response-code pie chart shifts to 503
- **Root cause (simulated):** the `get_db` dependency raises `OperationalError` before ever touching Postgres — same *symptom* a real outage produces
- **Recovery:** `POST /chaos/db-unavailable {"enable": false}`. In real life: check Postgres process/connectivity, check connection limits, check network policy between app and DB

## 2. High Latency
**Trigger:** `POST /chaos/high-latency {"milliseconds": 2000}`
- **Symptoms:** every endpoint feels slow, uniformly
- **Logs:** `latency_ms` field on every `request_completed` log line jumps by ~2000ms
- **Metrics:** `http_request_duration_seconds` histogram shifts right across all paths
- **Dashboard:** Executive p95 latency panel spikes; API dashboard shows it's NOT endpoint-specific (rules out one bad handler, points to something systemic — network, middleware, downstream infra)
- **Root cause (simulated):** injected in `ObservabilityMiddleware`, i.e. applies before any endpoint logic runs — representative of network/infra-level slowness
- **Recovery:** `POST /chaos/high-latency {"milliseconds": 0}`. In real life: check network path, load balancer, DNS resolution time, upstream infra health

## 3. Memory Spike
**Trigger:** `POST /chaos/memory-spike {"megabytes": 200}` (capped at 256MB for safety)
- **Symptoms:** process RSS grows; if sustained, container may hit its memory limit and get OOM-killed
- **Logs:** `{"level": "WARNING", "message": "chaos_memory_spike", "megabytes": 200}`
- **Metrics:** `process_resident_memory_bytes` (auto-exposed by `prometheus_client`'s built-in ProcessCollector) climbs
- **Dashboard:** add a `process_resident_memory_bytes` panel to the Executive dashboard to watch this live
- **Root cause (simulated):** a `bytearray` allocated and held in `chaos.memory_hog`, mimicking a real leak that never releases references
- **Recovery:** `POST /chaos/memory-clear`. In real life: identify the leaking code path (heap profiler, e.g. `tracemalloc`), restart the affected instance to relieve pressure short-term, ship a fix

## 4. CPU Spike
**Trigger:** `POST /chaos/cpu-spike {"seconds": 3}` (capped at 5s)
- **Symptoms:** the process pins a CPU core; other requests on the same worker queue behind it
- **Logs:** `chaos_cpu_spike_start` / `chaos_cpu_spike_end` bracketing the spike
- **Metrics:** `process_cpu_seconds_total` rate spikes; `http_requests_in_progress` may rise as requests queue
- **Dashboard:** correlate a CPU spike with a simultaneous latency spike on other endpoints — a classic "noisy neighbor" pattern
- **Root cause (simulated):** a bounded busy-loop; in real life, a runaway loop, inefficient algorithm, or unbounded regex backtracking
- **Recovery:** it self-resolves after the bounded duration here. In real life: identify and kill/restart the offending process, profile the code path, add resource limits (cgroups/container CPU limits) as a backstop

## 5. API Timeout
**Trigger:** run `python scripts/simulate_timeout.py` against a running instance
- **Symptoms:** the *client* gives up waiting; the server may still be processing when the client has already moved on
- **Logs:** on the client side, `httpx.TimeoutException`; server-side logs show the request completing normally, just late
- **Metrics:** `http_request_duration_seconds` for that path exceeds typical client timeout thresholds
- **Dashboard:** p95/p99 latency panel crossing your documented SLA line is the leading indicator, before actual timeout errors appear anywhere
- **Root cause:** this scenario deliberately has no dedicated toggle — see the script's docstring for why. It's demonstrating that a timeout is a *client* decision layered on top of scenario #6 (slow query) or #2 (high latency)
- **Recovery:** fix the underlying slowness (scenarios #2/#6); on the client side, ensure timeouts + retries + circuit breakers are configured sanely so one slow dependency doesn't cascade

## 6. 500 Error Storm
**Trigger:** `POST /chaos/error-storm {"rate": 0.5}` (0.0–1.0)
- **Symptoms:** a fraction of requests to `/orders` fail with `500`, at random
- **Logs:** `{"level": "ERROR", "message": "simulated_error_storm", "path": "/orders"}`
- **Metrics:** `http_requests_total{status_code="500"}` rate rises proportionally to the configured rate
- **Dashboard:** Executive error-rate panel crosses an alert threshold (this is exactly the signal Phase 5's Grafana alert rule would fire on)
- **Root cause (simulated):** random injection at the top of `create_order`; in real life, a bad deploy, a downstream dependency partially failing, or a resource exhaustion issue
- **Recovery:** `POST /chaos/error-storm {"rate": 0}`. In real life: roll back the bad deploy, or address the exhausted resource

## 7. Slow Query
**Trigger:** `POST /chaos/slow-query {"milliseconds": 1500}`
- **Symptoms:** `GET /orders/{id}` specifically is slow; other endpoints stay fast
- **Logs:** `latency_ms` on `/orders/{id}` rises; other paths' logs are unaffected
- **Metrics:** `db_query_duration_seconds{operation="select_order"}` rises while `http_request_duration_seconds` for OTHER paths stays flat — this contrast is exactly how you'd distinguish "slow query" from "high latency" (#2) in a real investigation
- **Dashboard:** API dashboard's per-endpoint latency panel isolates the one affected path
- **Root cause (simulated):** `time.sleep()` injected specifically around the DB call in `get_order`; in real life, a missing index, table bloat, or lock contention
- **Recovery:** `POST /chaos/slow-query {"milliseconds": 0}`. In real life: `EXPLAIN ANALYZE` the query, check for missing indexes (see Phase 3's indexing rationale), check for lock contention

## 8. Disk Almost Full
**Trigger:** `POST /chaos/disk-usage {"percent": 95}`
- **Symptoms (simulated):** a `disk_usage_percent_simulated` gauge crosses a critical threshold
- **Why this one is simulated rather than real:** actually filling a disk is destructive and unsafe to demonstrate, even in a throwaway container — this project models the *signal* honestly (see `docs/OBSERVABILITY.md`) rather than the literal mechanism. A real deployment would get this from `node_exporter`'s `node_filesystem_avail_bytes`, not from application code
- **Metrics:** `disk_usage_percent_simulated` gauge, clearly labeled as simulated in its HELP text
- **Dashboard:** add a stat panel with a red threshold at 90%
- **Root cause (in real life):** unrotated logs, orphaned Docker volumes/images, a runaway temp-file writer
- **Recovery:** `POST /chaos/disk-usage {"percent": 0}`. In real life: clear logs/temp files, expand the volume, set up log rotation and alerting before it becomes critical

## 9. External API Failure
**Trigger:** `POST /chaos/external-api-failure {"enable": true}`, then `POST /orders/{id}/ship`
- **Symptoms:** shipping fails with `502 Bad Gateway`; order creation and payment are unaffected
- **Logs:** `{"level": "ERROR", "message": "shipping_provider_unreachable", "order_id": "..."}`
- **Metrics:** `http_requests_total{path="/orders/{order_id}/ship", status_code="502"}` rises while other paths stay healthy
- **Dashboard:** isolated to one endpoint's response-code breakdown — a strong signal that the failure is a *dependency* problem, not our own code or DB
- **Root cause (simulated):** the ship endpoint deliberately raises before doing anything, standing in for a real third-party outage
- **Recovery:** `POST /chaos/external-api-failure {"enable": false}`. In real life: you can't fix a third party's outage — the real work is retries with backoff, a dead-letter queue for failed shipments, and clear customer-facing status communication

## 10. Service Crash
**Trigger:** `POST /chaos/service-crash` (⚠️ only test this against `docker-compose`, not bare `uvicorn` — you need the restart policy to see recovery)
- **Symptoms:** the container process exits; all in-flight requests fail; Docker (via `restart: unless-stopped` in `docker-compose.yml`) restarts it automatically
- **Logs:** `{"level": "CRITICAL", "message": "chaos_service_crash_triggered"}` is the last line before the process dies; then a fresh `"Application startup complete"` line from the new process
- **Metrics:** the Prometheus `up{job="opsguardian-api"}` metric drops to `0` for one scrape interval, then returns to `1` — this is precisely what the Executive dashboard's uptime panel is built to detect
- **Dashboard:** Executive uptime panel dips briefly; a real alerting setup would fire on `up == 0`
- **Root cause (simulated):** `os._exit(1)` called directly; in real life, an unhandled exception, OOM kill, or a bad health check triggering a forced restart
- **Recovery:** automatic, via Docker's restart policy — the point of this scenario is to prove the *recovery path* works, not just detect the failure. In real life: this only works if your health checks and restart policy are actually configured correctly, which is worth testing deliberately like this rather than discovering it during a real outage
