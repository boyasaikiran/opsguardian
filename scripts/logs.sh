#!/usr/bin/env bash
# logs.sh [service] -- follow logs for a service (default: api)
#
# Usage:
#   ./scripts/logs.sh          # follows the api service
#   ./scripts/logs.sh db       # follows Postgres's logs instead
#   ./scripts/logs.sh api ERROR  # api logs, filtered to lines containing "ERROR"

SERVICE="${1:-api}"
FILTER="${2:-}"

echo "== Following logs for service: $SERVICE =="
echo "(Ctrl+C to stop following -- this does NOT stop the service itself)"
echo

if [ -z "$FILTER" ]; then
  # -f: "follow", like `tail -f` -- keeps streaming new lines as they
  #     arrive instead of just printing what's there and exiting
  # --tail=50: start by showing the last 50 lines of history, not the
  #     entire log from container start (which could be huge)
  docker-compose logs -f --tail=50 "$SERVICE"
else
  # grep --line-buffered is needed here specifically because we're
  # piping a streaming/follow command through grep -- without it, grep
  # buffers output and you won't see matches appear in real time, only
  # in unpredictable chunks.
  docker-compose logs -f --tail=200 "$SERVICE" | grep --line-buffered "$FILTER"
fi
