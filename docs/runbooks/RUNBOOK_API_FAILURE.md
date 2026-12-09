# RUNBOOK: API Failure (5xx storm / external dependency failure)

**Service:** opsguardian-api
**Severity guidance:** SEV1 if internal (our own 500s), SEV2-3 if an
external dependency (we can't fix a third party directly)
**Related chaos scenarios:** `docs/INCIDENT_SCENARIOS.md` #6 (error storm)
and #9 (external API failure / shipping provider)

---

## 1. Detection

- **Grafana alert** on error rate crossing threshold on the Executive
  dashboard
- **API dashboard's response-code breakdown panel** showing a spike in
  4xx/5xx for a specific endpoint or across the board

## 2. Validation

```bash
# Confirm it's a real, sustained pattern, not one bad request
curl -s -X POST http://localhost:8000/orders -o /dev/null -w "%{http_code}\n"
```
Check whether it's isolated to one endpoint (points to that endpoint's
dependency) or system-wide (points to something shared — DB, or a bad
deploy affecting everything).

## 3. Diagnosis — is this OUR bug or a DEPENDENCY failing?

This is the fork in the road for this runbook:

**Our own 500s** (e.g. `/orders` failing):
```bash
docker-compose logs api --tail 100 | grep -i error
```
Look for stack traces, not just the structured "simulated_error_storm"
style log lines you'd see in the chaos-triggered version of this — a
real incident will show an actual Python traceback. Common real causes:
a bad deploy, an unhandled edge case in new code, a resource exhaustion
issue (see RUNBOOK_HIGH_LATENCY.md if it's connection-pool related).

**A downstream dependency failing** (e.g. `/orders/{id}/ship` failing
with `502`):
```bash
docker-compose logs api --tail 100 | grep shipping_provider_unreachable
```
502s specifically (as opposed to 500s) are this app's convention for "a
dependency I called failed" — see `app/routers/orders.py`'s `ship_order`
handler. This distinction matters: **you cannot fix a third party's
outage**, so the response here is fundamentally different from the "our
own bug" path.

## 4. Recovery

**If it's our own bug (500s from a bad deploy):**
```bash
# Roll back to the last known-good image/commit
git log --oneline -5  # identify the last good commit
docker-compose up -d --build  # after checking out that commit
```

**If it's a downstream dependency (502s):**
- You cannot fix the third party. The real recovery work is:
  - Confirm via their status page / support channel whether they're aware
  - Implement or verify retry-with-backoff is in place for that call
  - Consider a circuit breaker so repeated failures stop hammering a
    downed dependency and fail fast instead
  - Queue the failed operations (e.g. a dead-letter queue for shipments)
    to replay once the dependency recovers, rather than losing them

**Document either path:**
```bash
curl -s -X POST http://localhost:8000/incidents \
  -H "Content-Type: application/json" \
  -d '{"service": "opsguardian-api", "severity": "SEV1", "description": "500 error storm on /orders following deploy X", "owner": "<your name>"}'

curl -s -X POST http://localhost:8000/incidents/<incident_id>/recovery \
  -H "Content-Type: application/json" \
  -d '{"action": "rolled back to commit abc123", "outcome": "success", "performed_by": "<your name>"}'
```

## 5. Verification

```bash
for i in 1 2 3 4 5; do curl -s -o /dev/null -w "%{http_code}\n" -X POST http://localhost:8000/orders; done
# All should return 201
```
Watch the response-code breakdown panel return to a healthy mix (mostly
2xx) for at least 10 minutes.

## 6. Escalation Criteria

Escalate if:
- Error rate exceeds 20% of traffic on a core endpoint (orders/payments)
- Root cause is an external dependency with no ETA from their side and
  no viable workaround (queueing/retry doesn't help if the queue itself
  will overflow)
- A rollback doesn't resolve it — indicates the bug may not be in the
  most recent deploy, requiring wider investigation
