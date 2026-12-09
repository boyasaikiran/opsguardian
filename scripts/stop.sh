#!/usr/bin/env bash
set -e

echo "== OpsGuardian: stopping full stack =="
echo

# docker-compose down (as opposed to `docker-compose stop`):
#   `stop`  pauses containers but keeps them + their state around, so a
#           later `docker-compose start` resumes instantly. Good for a
#           short break.
#   `down`  removes the containers and the network entirely (but NOT the
#           named volumes -- pgdata and grafana-data survive by default,
#           see docker-compose.yml). This is the more thorough teardown,
#           closer to what you'd want before a fresh demo or after
#           finishing for the day.
docker-compose down

echo
echo "Stack stopped. Postgres and Grafana data volumes were preserved."
echo "To also wipe the database (start completely fresh), run:"
echo "  docker-compose down -v"
