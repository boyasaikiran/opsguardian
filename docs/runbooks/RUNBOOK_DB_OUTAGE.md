# RUNBOOK: Database Outage

**Service:** opsguardian-api
**Severity guidance:** SEV1 (all DB-backed endpoints fail)
**Related chaos scenario:** `docs/INCIDENT_SCENARIOS.md` #1

---

## 1. Detection

You'll typically notice this one of three ways, roughly in order of how
fast they fire:

- **Grafana alert** on the Executive dashboard's error-rate panel crossing
  threshold (>5% for 2min is a reasonable starting alert rule)
- **`/health/ready` failing** — if you have an external uptime check
  hitting this endpoint, it will flip to `503` immediately
- **Customer/user reports** of orders or payments failing — the slowest
  and worst way to find out, which is why the two above should catch it first

Confirm with:
```bash
curl -s http://localhost:8000/health/ready
# Expect: {"status": "not_ready", "database": "unreachable", ...}
```

## 2. Validation

Before assuming it's real, rule out a one-off blip:

```bash
# Check it's not just one bad request -- hit it 3 times
for i in 1 2 3; do curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8000/health/ready; done
```

If all three return `503`, this is a real, sustained outage, not noise.
Check the Executive dashboard's error-rate panel to confirm it's affecting
a meaningful fraction of traffic, not an isolated dependency.

## 3. Diagnosis

```bash
# Check application logs for the specific error
docker-compose logs api --tail 50 | grep database_unavailable

# Check Postgres container health directly
docker-compose ps db
docker-compose logs db --tail 50
```

Common root causes, in likely order:
1. Postgres container crashed or was OOM-killed (`docker-compose logs db`
   will show it)
2. Connection pool exhausted on the app side — check the
   `db_pool_connections_in_use / db_pool_size` ratio on the API dashboard;
   if it's pegged near 1.0, this is a leak or under-provisioned pool, not
   Postgres itself being down
3. Network partition between `api` and `db` containers (rare in a single
   `docker-compose` network, more relevant in a real multi-host deployment)
4. Postgres out of connections (`FATAL: too many connections`) — check
   Postgres's own logs for this exact message

## 4. Recovery

**If Postgres crashed:**
```bash
docker-compose restart db
# wait for healthcheck to pass
docker-compose ps db  # should show "healthy"
```

**If the app's connection pool is exhausted (not Postgres itself):**
```bash
docker-compose restart api
```

**Open (or confirm) the incident record**, so the timeline is documented:
```bash
curl -s -X POST http://localhost:8000/incidents \
  -H "Content-Type: application/json" \
  -d '{"service": "opsguardian-api", "severity": "SEV1", "description": "Database outage", "owner": "<your name>"}'
# Note the returned incident id for the next steps
```

Log each recovery action taken:
```bash
curl -s -X POST http://localhost:8000/incidents/<incident_id>/recovery \
  -H "Content-Type: application/json" \
  -d '{"action": "restarted db container", "outcome": "success", "performed_by": "<your name>"}'
```

## 5. Verification

```bash
curl -s http://localhost:8000/health/ready
# Expect: {"status": "ready", "database": "reachable"}

curl -s -X POST http://localhost:8000/orders
# Expect: 201, a real order created
```

Watch the Executive dashboard's error-rate panel return to baseline for
at least 5 minutes before declaring this resolved — a quick recovery that
regresses a few minutes later is a very common false-resolution pattern.

Close out the incident:
```bash
curl -s -X POST http://localhost:8000/incidents/<incident_id>/events \
  -H "Content-Type: application/json" \
  -d '{"note": "Confirmed recovered, error rate back to baseline for 10min", "new_status": "resolved"}'
```

## 6. Escalation Criteria

Escalate beyond on-call (page a senior engineer / DBA) if:
- Postgres won't come back up after a container restart
- Data corruption is suspected (not just unavailability)
- The outage has lasted more than 15 minutes with no identified root cause
- This is the second occurrence within 24 hours (indicates an unresolved
  underlying issue, not a one-off)
