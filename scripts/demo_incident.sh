#!/usr/bin/env bash
# demo_incident.sh -- runs through one full incident lifecycle against a
# RUNNING instance (start it first with ./scripts/start.sh, or run
# `uvicorn app.main:app` directly). This is meant to be run live to
# demonstrate the whole project working end to end, not just read.
set -e

BASE_URL="${BASE_URL:-http://localhost:8000}"

# jq is a command-line JSON processor -- lets us pull one field (like
# .id) out of a JSON response instead of eyeballing it. If you don't
# have it installed: `apt-get install jq` (Linux) or `brew install jq` (Mac).
if ! command -v jq &> /dev/null; then
  echo "This script needs 'jq' (a JSON parser for the command line)."
  echo "Install it with: apt-get install jq   (or: brew install jq)"
  exit 1
fi

echo "== 1. Confirm the API is healthy before we start =="
curl -s "$BASE_URL/health/live" | jq
echo

echo "== 2. Trigger a simulated database outage =="
curl -s -X POST "$BASE_URL/chaos/db-unavailable" -H "Content-Type: application/json" -d '{"enable": true}' | jq
echo "This auto-opens a SEV1 incident behind the scenes (Phase 6 -> Phase 7 integration)."
sleep 1
echo

echo "== 3. Confirm the app is degrading correctly =="
curl -s -o /dev/null -w "POST /orders during outage -> HTTP %{http_code} (expect 503)\n" -X POST "$BASE_URL/orders"
echo

echo "== IMPORTANT, worth noticing: we canNOT query GET /incidents right now. =="
echo "== The incident tracker lives in the SAME database as everything else,  =="
echo "== so it's down too during a DB outage. This is a real architectural    =="
echo "== lesson -- it's exactly why production monitoring/alerting systems    =="
echo "== (PagerDuty, Alertmanager) deliberately run on infrastructure          =="
echo "== decoupled from what they monitor, not the same database.             =="
echo

echo "== 4. Recover: disable the chaos scenario (this auto-resolves the incident) =="
curl -s -X POST "$BASE_URL/chaos/db-unavailable" -H "Content-Type: application/json" -d '{"enable": false}' | jq
sleep 1
echo

echo "== 5. Confirm the API recovered =="
curl -s -o /dev/null -w "POST /orders after recovery -> HTTP %{http_code} (expect 201)\n" -X POST "$BASE_URL/orders"
echo

echo "== 6. NOW we can query the incident tracker again -- find what was auto-created and auto-resolved =="
INCIDENT_ID=$(curl -s "$BASE_URL/incidents?status=resolved&service=opsguardian-api" | jq -r '.[0].id')
echo "Incident ID: $INCIDENT_ID"
curl -s "$BASE_URL/incidents/$INCIDENT_ID" | jq '{status, severity, detected_at, resolved_at, mttr_seconds}'
echo

echo "== 7. Log a closing note, for the record =="
curl -s -X POST "$BASE_URL/incidents/$INCIDENT_ID/events" \
  -H "Content-Type: application/json" \
  -d '{"note": "Confirmed recovered post-hoc; DB outage was the chaos-simulated root cause."}' | jq
echo

echo "== Demo complete. Check the Grafana Incident dashboard to see this incident's =="
echo "== MTTR reflected in the aggregate panels (localhost:3000).                   =="
