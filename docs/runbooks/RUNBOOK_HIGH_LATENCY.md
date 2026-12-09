# RUNBOOK: High Latency

**Service:** opsguardian-api
**Severity guidance:** SEV2 (degraded, not down) — escalate to SEV1 if it's
causing downstream timeouts/failures (see RUNBOOK_API_FAILURE.md)
**Related chaos scenarios:** `docs/INCIDENT_SCENARIOS.md` #2 (high latency) and #7 (slow query)

---

## 1. Detection

- **Grafana alert** on the Executive dashboard's p95 latency panel
  crossing threshold
- **API dashboard** showing endpoint latency climbing
- Client-side symptom: increased timeout errors from callers (see
  RUNBOOK_API_FAILURE.md if this has progressed to actual failures, not
  just slowness)

## 2. Validation

The single most important diagnostic question in this runbook: **is it
every endpoint, or just one?** This determines which of two very
different root causes you're chasing.

```bash
# Check p95 latency broken down by endpoint (API dashboard does this
# visually; this is the underlying query)
# PromQL: histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket[5m])) by (le, path))
```

- **All endpoints slow, roughly equally** → systemic issue (network,
  infra, middleware-level) → go to Diagnosis Path A
- **One specific endpoint slow, others normal** → localized issue (that
  endpoint's query, or a downstream dependency it calls) → go to
  Diagnosis Path B

## 3. Diagnosis

**Path A — systemic slowness (all endpoints affected):**
```bash
docker stats  # check CPU/memory pressure on the api container
docker-compose logs api --tail 100  # look for GC pauses, connection pool warnings
```
Check the API dashboard's `db_pool_connections_in_use / db_pool_size`
ratio — if the pool is saturated, every request queues waiting for a
connection, which looks exactly like uniform latency across all endpoints
even though the actual cause is DB-adjacent.

**Path B — one endpoint affected:**
```bash
# Compare http_request_duration_seconds (total request time) against
# db_query_duration_seconds (time spent specifically in the DB call) for
# that endpoint's operation label. If db_query_duration_seconds accounts
# for nearly all of the total, it's a slow query, not app-side logic.
```
If it's a slow query: check for a missing index (see Phase 3's schema —
`ix_incidents_status`, `ix_incidents_service`, etc. exist for exactly
this reason), table bloat, or lock contention from a concurrent long
transaction.

## 4. Recovery

**If systemic (Path A) and caused by connection pool saturation:**
```bash
docker-compose restart api  # relieves pressure short-term
```
Then plan a real fix: increase pool size (SQLAlchemy `pool_size` /
`max_overflow`) or find and fix whatever is holding connections open too
long.

**If localized to one endpoint's query (Path B):**
- Add the missing index via a new Alembic migration (see Phase 3 for the
  pattern), don't hand-edit the schema
- If it's lock contention, identify and shorten the blocking transaction

**Document it:**
```bash
curl -s -X POST http://localhost:8000/incidents \
  -H "Content-Type: application/json" \
  -d '{"service": "opsguardian-api", "severity": "SEV2", "description": "High latency on GET /orders/{id}", "owner": "<your name>"}'
```

## 5. Verification

```bash
# Re-check p95 latency has returned below your SLA threshold, sustained
# for at least 10 minutes -- latency issues are especially prone to
# looking fixed for a moment and then recurring under load
```
Watch the specific endpoint (or the whole system, for Path A) on the API
dashboard, not just a single spot-check curl — a single fast response
doesn't rule out intermittent slowness under real traffic patterns.

## 6. Escalation Criteria

Escalate if:
- p95 latency exceeds 2x your documented SLA for more than 15 minutes
- The slowness is causing cascading timeouts in downstream/dependent
  systems (this has crossed into RUNBOOK_API_FAILURE.md territory)
- Root cause isn't identified within 30 minutes and latency isn't improving
