#!/usr/bin/env bash
# start.sh -- brings up the full OpsGuardian stack.
#
# set -e: if ANY command in this script fails, stop immediately instead
# of plowing ahead with a broken stack. This is a basic but important
# bash habit -- without it, a failed `docker-compose build` would still
# let the script "succeed" and print a misleading "started!" message.
set -e

echo "== OpsGuardian: starting full stack =="
echo "(api + postgres + prometheus + grafana)"
echo

# docker-compose up:    starts every service defined in docker-compose.yml
#   --build:            rebuild the api image first, so code changes are
#                        picked up (without this, Docker reuses a cached
#                        image and your changes won't appear -- a very
#                        common early mistake)
#   -d:                 "detached" -- run in the background and return
#                        control to your terminal, instead of streaming
#                        logs and blocking until you press Ctrl+C
docker-compose up --build -d

echo
echo "Waiting for services to become healthy..."
sleep 5

echo
echo "== Status =="
docker-compose ps

echo
echo "== Endpoints =="
echo "  API:        http://localhost:8000"
echo "  API docs:   http://localhost:8000/docs   (FastAPI's auto-generated Swagger UI)"
echo "  Prometheus: http://localhost:9090"
echo "  Grafana:    http://localhost:3000  (login: admin / admin)"
echo
echo "Run ./scripts/logs.sh to follow the API's logs."
echo "Run ./scripts/demo_incident.sh to see a full incident lifecycle end to end."
