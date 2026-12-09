# OpsGuardian — Production Incident Response Sandbox

A containerized FastAPI service with end-to-end observability
(Prometheus + Grafana), genuinely triggerable failure simulation, a
real incident-management API, and documented runbooks — built to
practice the full production-support lifecycle: **detect → diagnose →
recover → document.**

This isn't a demo that only shows the happy path. Every failure mode
below is real, triggerable code (not a description), every dashboard
queries real metrics, and every runbook command works against the
actual running system.

## Table of Contents
- [Architecture](#architecture)
- [Quick Start](#quick-start)
- [Local Development (without Docker)](#local-development-without-docker)
- [Monitoring & Dashboards](#monitoring--dashboards)
- [Incident Simulation Guide](#incident-simulation-guide)
- [Folder Structure](#folder-structure)
- [Technologies](#technologies)
- [Testing](#testing)
- [Documentation Index](#documentation-index)
- [Future Improvements](#future-improvements)

## Architecture

```
Client → FastAPI (orders/payments/inventory/health/metrics)
              │
              ├── PostgreSQL (orders, incidents, incident_events,
              │                recovery_events, metrics_snapshots)
              │
              └── /metrics ──scraped by──> Prometheus ──queried by──> Grafana
                                                                          │
                                                                    alert rules
                                                                          │
                                                                          ▼
                                                          /chaos triggers failures
                                                          which auto-open real
                                                          /incidents records
```

Full architecture rationale (why each technology, data flow, component
responsibilities) is in the project's Phase 1 design notes; the short
version: FastAPI + SQLAlchemy + Postgres for the app, Prometheus +
Grafana for observability, Docker Compose to run it all as one
reproducible stack, and a `/chaos` control surface that closes the loop
between "a failure happens" and "a real incident record exists for it."

![architecture diagram placeholder](docs/screenshots/architecture.png)
*(Screenshot placeholder — export the diagram above or a Grafana view here)*

## Quick Start

```bash
git clone https://github.com/boyasaikiran/opsguardian
cd opsguardian
chmod +x scripts/*.sh
./scripts/start.sh
```

This builds and starts everything: API, Postgres, Prometheus, Grafana.

| Service | URL |
|---|---|
| API | http://localhost:8000 |
| API docs (Swagger) | http://localhost:8000/docs |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000 (`admin` / `admin`) |

Then run the live end-to-end demo:
```bash
./scripts/demo_incident.sh
```
This triggers a real simulated outage, shows the API degrading, shows
an incident being auto-created, recovers it, and shows the incident
auto-resolving with a real MTTR value — all against the running stack.

![dashboard screenshot placeholder](docs/screenshots/executive-dashboard.png)
*(Screenshot placeholder — capture the Executive dashboard mid-incident)*

Shut everything down:
```bash
./scripts/stop.sh
```

New to Docker/Linux? See **[docs/LINUX_DEVOPS_GUIDE.md](docs/LINUX_DEVOPS_GUIDE.md)**
— it assumes no prior experience and explains every command used here.

## Local Development (without Docker)

```bash
pip install -r requirements.txt --break-system-packages
cp .env.example .env   # defaults to a local SQLite file if you skip this
alembic upgrade head    # REQUIRED before first run -- see the note below
uvicorn app.main:app --reload
```

> **Don't skip `alembic upgrade head`.** Since Phase 3, the app no
> longer auto-creates its schema on startup (that's `create_all()`,
> a dev-only shortcut we deliberately removed once real migrations
> existed). Forgetting this step produces a confusing `503` that looks
> identical to a simulated database outage — see
> `docs/LINUX_DEVOPS_GUIDE.md` for exactly how that trips people up.

Run the tests:
```bash
python -m pytest tests/ --cov=app --cov-report=term-missing
```

## Monitoring & Dashboards

Three Grafana dashboards, auto-provisioned on startup (no manual setup):

- **Executive** — uptime, requests/min, error rate, p95 latency
- **API Detail** — per-endpoint latency, throughput, response-code breakdown, in-flight requests
- **Incident Management** — open incidents, MTTR, severity/service breakdown, recent recovery actions (queries **Postgres**, not Prometheus — see [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md) for why)

Full metric reference, including which spec requirements are real
metrics vs. computed PromQL, is in
**[docs/OBSERVABILITY.md](docs/OBSERVABILITY.md)**.

![grafana dashboards placeholder](docs/screenshots/grafana-dashboards.png)
*(Screenshot placeholder — capture all three dashboards)*

## Incident Simulation Guide

Every failure mode is controlled via the `/chaos` API (see
`app/routers/chaos.py`). Example:

```bash
# Simulate a database outage
curl -X POST http://localhost:8000/chaos/db-unavailable \
  -H "Content-Type: application/json" -d '{"enable": true}'

# Watch it auto-create a real incident, then recover it
curl -X POST http://localhost:8000/chaos/db-unavailable \
  -H "Content-Type: application/json" -d '{"enable": false}'
```

All 10 required scenarios (DB outage, high latency, memory spike, CPU
spike, API timeout, 500 error storm, slow query, disk almost full,
external API failure, service crash) are documented with symptoms →
logs → metrics → dashboard behavior → root cause → recovery in
**[docs/INCIDENT_SCENARIOS.md](docs/INCIDENT_SCENARIOS.md)**.

Three of them are formalized as SOPs in **`docs/runbooks/`**:
[DB Outage](docs/runbooks/RUNBOOK_DB_OUTAGE.md) ·
[High Latency](docs/runbooks/RUNBOOK_HIGH_LATENCY.md) ·
[API Failure](docs/runbooks/RUNBOOK_API_FAILURE.md)

> ⚠️ The `/chaos` endpoints only exist because this is a training
> sandbox. A real production system would never ship a runtime
> endpoint that can inject failures or kill the process — see
> `app/config.py`'s `enable_chaos` flag and the comments in
> `app/routers/chaos.py` for why.

## Folder Structure

```
opsguardian/
├── app/
│   ├── main.py              # FastAPI app assembly, exception handlers
│   ├── config.py            # Settings, all from env vars
│   ├── core/
│   │   ├── logging.py       # Structured JSON logging + request-id context
│   │   ├── metrics.py       # Prometheus metric definitions
│   │   ├── middleware.py    # Request ID, timing, logging, metrics -- one place
│   │   ├── db_metrics.py    # SQLAlchemy pool instrumentation
│   │   ├── chaos.py         # Failure-simulation state
│   │   └── incidents.py     # Incident lifecycle logic (status transitions, MTTR)
│   ├── db/
│   │   ├── database.py      # Engine, session, get_db dependency
│   │   └── models.py        # Orders, Incidents, IncidentEvents, RecoveryEvents, MetricsSnapshots
│   ├── routers/              # orders, payments, inventory, health, incidents, chaos
│   └── schemas/               # Pydantic request/response models
├── migrations/                # Alembic migrations (real schema history, not create_all())
├── tests/                      # 41 tests, 100% coverage (see docs/TESTING.md)
├── docker-compose.yml          # api + db + prometheus + grafana
├── Dockerfile
├── prometheus/prometheus.yml
├── grafana/
│   ├── provisioning/            # datasources (Prometheus + Postgres) + dashboard loader
│   └── dashboards/               # the 3 dashboard JSON files
├── scripts/
│   ├── start.sh / stop.sh / logs.sh   # commented for Docker/Linux beginners
│   ├── demo_incident.sh                # live end-to-end incident walkthrough
│   ├── simulate_timeout.py             # client-timeout demonstration
│   └── generate_dashboards.py          # how the Grafana JSON was built
└── docs/                          # every reference doc listed below
```

## Technologies

Python · FastAPI · SQLAlchemy · Alembic · PostgreSQL · Docker · Docker
Compose · Prometheus · Grafana · Pytest · structured JSON logging

## Testing

**41 tests, 100% statement coverage** (one deliberate, documented
exclusion for a Postgres-only code branch untestable against SQLite —
see `.coveragerc`). Every test's purpose is explained, not just its
existence, in **[docs/TESTING.md](docs/TESTING.md)** — including two
real bugs the test-writing process itself caught.

```bash
python -m pytest tests/ --cov=app --cov-report=term-missing
```

## Documentation Index

| Doc | Covers |
|---|---|
| [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md) | Every metric, its PromQL, and why some things are computed instead of stored |
| [docs/INCIDENT_SCENARIOS.md](docs/INCIDENT_SCENARIOS.md) | All 10 failure scenarios in full symptom→recovery detail |
| [docs/runbooks/](docs/runbooks/) | Formal SOPs for the top 3 scenarios |
| [docs/TESTING.md](docs/TESTING.md) | What every test validates, and why |
| [docs/LINUX_DEVOPS_GUIDE.md](docs/LINUX_DEVOPS_GUIDE.md) | Docker/Linux commands, assuming zero prior experience |
| [docs/INTERVIEW_PREP.md](docs/INTERVIEW_PREP.md) | 30 technical questions with answers grounded in this project's actual implementation |
| [docs/RESUME_MATERIAL.md](docs/RESUME_MATERIAL.md) | Project section, bullets, elevator pitch, and interview explanation |

## Future Improvements

Honest, not padded — things a longer-lived version of this project
would add next:

- **Authentication/authorization** — there is none currently; `active_incidents`-adjacent metrics like "active users" were deliberately left out rather than faked for exactly this reason (see `docs/OBSERVABILITY.md`)
- **A real alerting pipeline** — Grafana alert *rules* exist as documented PromQL, but wiring them to an actual Alertmanager → webhook → auto-incident-creation pipeline (rather than the direct `/chaos` → `/incidents` integration used here) would be more realistic
- **CI/CD** — running `pytest` and `alembic upgrade head` against a throwaway Postgres container (e.g. via `testcontainers`) on every push, closing the one coverage gap noted in `docs/TESTING.md`
- **Structured log shipping** — logs currently go to stdout only; a real deployment would ship them to Loki/ELK/CloudWatch to make the "correlate a request_id across logs" story actually queryable at scale
- **Multi-instance deployment** — currently a single API container; horizontal scaling would surface new failure modes (e.g. sticky-session assumptions, distributed connection pool limits) worth simulating
