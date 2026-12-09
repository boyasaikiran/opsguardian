# Linux & DevOps Guide (assumes zero prior Linux experience)

This walks through everything you need to operate OpsGuardian day to
day. Every command here is one you'll actually use while working on
this project, not a generic Linux tutorial.

## 1. The scripts (start here)

```bash
chmod +x scripts/*.sh    # makes the scripts executable -- Linux won't
                          # run a script unless its "execute" permission
                          # bit is set. You only need to do this once.

./scripts/start.sh        # builds and starts the full stack
./scripts/logs.sh         # follows the API's logs live
./scripts/logs.sh db      # follows Postgres's logs instead
./scripts/logs.sh api ERROR   # api logs, filtered to only ERROR lines
./scripts/demo_incident.sh    # runs a full incident lifecycle live
./scripts/stop.sh         # tears the stack down
```

Read `scripts/start.sh` and `scripts/stop.sh` — they're short and every
line is commented explaining what it does and why.

## 2. Docker Compose commands you'll actually use

| Command | What it does |
|---|---|
| `docker-compose up --build -d` | Build images (if changed) and start everything in the background |
| `docker-compose ps` | Show which containers are running and their health status |
| `docker-compose logs -f api` | Stream (follow) one service's logs |
| `docker-compose restart api` | Restart just one service, without touching the others |
| `docker-compose down` | Stop and remove containers + network (data volumes survive) |
| `docker-compose down -v` | Same, but also delete volumes (wipes the Postgres database) |
| `docker-compose exec api bash` | Open an interactive shell **inside** the running api container — useful for poking around when something's confusing |

## 3. Linux process inspection

Once you're inside a container (`docker-compose exec api bash`) or on
your host machine:

```bash
ps aux              # list every running process
ps aux | grep uvicorn   # list only processes matching "uvicorn"
top                  # live, updating view of CPU/memory per process
                      # (press 'q' to quit)
```

`docker stats` (run on your **host**, not inside a container) shows
CPU/memory per **container** — this is what you'd watch live during the
Phase 6 memory-spike or cpu-spike chaos scenarios to see the resource
usage actually change.

## 4. Log inspection

```bash
docker-compose logs api                  # all logs so far, then exit
docker-compose logs -f api               # same, but keep streaming new lines
docker-compose logs --tail=50 api        # only the most recent 50 lines
docker-compose logs api | grep ERROR     # only lines containing "ERROR"
docker-compose logs api | grep <request_id>   # follow one specific
                                          # request across every log
                                          # line it produced -- this is
                                          # the whole point of the
                                          # request_id in every log line
                                          # from Phase 2
```

Because our logs are JSON (Phase 2), you can pipe them through `jq` for
nicer formatting:
```bash
docker-compose logs api | grep '"level": "ERROR"' | jq
```

## 5. curl testing patterns

```bash
curl http://localhost:8000/health/live          # simple GET
curl -X POST http://localhost:8000/orders       # POST with no body
curl -X POST http://localhost:8000/chaos/high-latency \
  -H "Content-Type: application/json" \
  -d '{"milliseconds": 500}'                    # POST with a JSON body

curl -i http://localhost:8000/health/live        # -i: show response headers too
curl -s -o /dev/null -w "%{http_code}\n" ...     # print ONLY the HTTP
                                                  # status code, useful
                                                  # in scripts (see
                                                  # demo_incident.sh)
```

`-s` = "silent" (suppress the progress bar). `-o /dev/null` = throw away
the response body, we only want the status code from `-w`.

## 6. Environment variables

Never hardcode config — this project reads everything from environment
variables via `app/config.py`'s `Settings` class. Three ways they get set:

1. **`docker-compose.yml`** sets them directly for containers (see the
   `environment:` block under the `api` service) — this is what actually
   runs in the demo
2. **`.env` file** (copy `.env.example` to `.env`) — useful if you're
   running `uvicorn` directly on your host, outside Docker
3. **Shell export**, for a one-off override:
   ```bash
   LOG_LEVEL=DEBUG uvicorn app.main:app --reload
   ```

## 7. A real gotcha we hit building this project (worth internalizing)

While preparing this guide, running the demo against a **fresh** local
database (no Docker, just `uvicorn` directly) produced a confusing
result: triggering the `db-unavailable` chaos scenario returned a
`503` from the chaos endpoint itself — not what you'd expect. The
actual cause: the database tables didn't exist yet, because
**migrations hadn't been run** (`alembic upgrade head`). The error
message happened to look identical to the *simulated* outage, which
made it briefly confusing to debug.

The fix was simple (`alembic upgrade head` before starting), but the
lesson is the real value: **always apply migrations before starting the
app**, and if you ever see an unexpected `503`/database error, check
`alembic current` before assuming it's the failure you meant to trigger.

```bash
alembic current    # shows which migration is currently applied
alembic upgrade head   # applies any pending migrations
```

## 8. Another real lesson, from building `demo_incident.sh`

Triggering `db-unavailable` chaos and then immediately trying to query
`GET /incidents` to find the auto-created incident **also fails with
503** — because the incident tracker lives in the *same* database as
everything else. This isn't a bug; it's an accurate simulation of a
real architectural weakness: if your monitoring/incident system shares
infrastructure with what it monitors, an outage can blind you to itself.
It's exactly why production alerting systems (PagerDuty, Alertmanager)
run on separate infrastructure from what they're watching. See
`scripts/demo_incident.sh` for how the demo works around this — by
checking the incident only *after* the outage clears — and be ready
to explain this distinction if it comes up in an interview.
