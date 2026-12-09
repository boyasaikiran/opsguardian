# OpsGuardian — Resume Material

Every claim below is backed by something in this repo — cross-reference
`docs/TESTING.md` for the test/coverage numbers, `docs/INCIDENT_SCENARIOS.md`
for the failure count, and the `grafana/dashboards/` folder for the
dashboard count. Nothing here is rounded up past what's actually true.

---

## ATS-Optimized Project Section

**OpsGuardian — Production Incident Response Sandbox** *(Personal Project)*
*Python, FastAPI, PostgreSQL, Docker, Prometheus, Grafana, SQLAlchemy, Alembic, Pytest*

Designed and built a containerized backend system simulating full
production incident-response lifecycle — detection, diagnosis,
recovery, and documentation — for a FastAPI service with PostgreSQL
persistence. Implemented structured JSON logging with request-ID
correlation, Prometheus instrumentation (HTTP, database, and connection-pool
metrics), and three auto-provisioned Grafana dashboards. Built a
failure-simulation system covering 10 realistic production incident
types (database outages, latency spikes, resource exhaustion, cascading
dependency failures) that automatically opens and resolves real
incident records via a REST API with an enforced status state machine.
Achieved 100% test coverage across 41 tests and documented three formal
incident-response runbooks (SOPs).

## 4 Resume Bullets

- Built a containerized FastAPI + PostgreSQL backend with end-to-end
  observability (Prometheus metrics, structured JSON logging with
  request-ID correlation) and 3 auto-provisioned Grafana dashboards,
  achieving 100% test coverage across 41 automated tests
- Designed and implemented a REST incident-management API with an
  enforced status state machine (open → investigating → mitigated →
  resolved), backed by a normalized PostgreSQL schema (5 tables) with
  Alembic migrations and purpose-built composite indexes
- Engineered a failure-simulation framework covering 10 production
  incident types (database outages, latency/CPU/memory spikes,
  cascading dependency failures) that automatically creates and
  resolves real incident records, closing the loop between detection
  and documentation
- Authored 3 formal incident-response runbooks (SOPs) and a full
  observability reference mapping every required metric to either a
  Prometheus instrumentation point or a documented PromQL query

## Technical Stack

**Backend:** Python, FastAPI, SQLAlchemy, Alembic, Pydantic
**Database:** PostgreSQL (with SQLite for local dev/test)
**Infrastructure:** Docker, Docker Compose
**Observability:** Prometheus, Grafana, structured JSON logging
**Testing:** Pytest, pytest-cov (100% statement coverage)

## Elevator Pitch (30 seconds)

"I built OpsGuardian, a containerized FastAPI backend that simulates
how real production teams monitor and respond to incidents. It's fully
instrumented with Prometheus and Grafana, and it has a working
incident-management API — so when I simulate a failure like a database
outage or a latency spike, it automatically opens a real incident
record, and resolving the failure automatically closes it, with MTTR
calculated from real timestamps. I wrote formal runbooks for the top
scenarios and got the whole thing to 100% test coverage. It's meant to
demonstrate the full loop — detect, diagnose, recover, document — not
just another CRUD API."

## 3-Minute Interview Explanation

"The goal was to build something that actually demonstrates production
support and reliability engineering skills, not just backend CRUD. So
I built a FastAPI service — orders, payments, inventory endpoints — but
the real focus is everything *around* it.

Every request gets a request ID, gets logged as structured JSON, and
gets recorded into Prometheus — automatically, through one middleware
layer, so no endpoint has to remember to instrument itself. I exposed
metrics for request latency, error rates, database query time, and even
connection-pool saturation using SQLAlchemy's pool events. All of that
feeds three Grafana dashboards: an executive overview, an API detail
view, and an incident-management view — and that last one actually
queries Postgres directly instead of Prometheus, because things like
MTTR are historical facts that live in the database, not in
Prometheus's retention window. That's a deliberate design choice I can
walk through.

Then there's the incident side. I built a real `/incidents` API with a
proper state machine — you can't jump straight from resolved back to
mitigated, for example, only through investigation. And I built a
`/chaos` API that can trigger 10 different realistic failure modes —
database outages, slow queries, memory spikes, cascading dependency
failures. Here's the part I'm most proud of: triggering one of these
failures automatically opens a real incident record, and clearing it
automatically resolves that incident. That's not just two features
sitting next to each other — they're actually wired together.

Building that integration surfaced a real bug, which I think is
actually a good story for an interview: while the database-outage
scenario was active, I tried to verify the incident was created by
calling the incidents API itself — but that API depends on the same
database that was 'down,' so it also failed. It took me a minute to
realize that wasn't a bug in my incident logic, it was an accurate
simulation of a real architectural weakness — which is exactly why
production alerting systems like PagerDuty run on separate
infrastructure from what they monitor. I wrote that lesson directly
into the project's docs.

Everything is containerized with Docker Compose — API, Postgres,
Prometheus, Grafana, one command to start. I wrote three formal
runbooks with real, copy-pasteable commands against the actual system.
And the whole thing has 100% test coverage across 41 tests, with one
deliberately documented exclusion I can explain rather than a number I
just claimed."

## Recruiter Value Proposition

A candidate who can talk fluently about observability, incident
management, and reliability engineering — not just "I can write REST
APIs." This project demonstrates:
- **Production-mindset thinking**: liveness vs. readiness, graceful
  degradation (503s instead of stack traces), and explicit tradeoff
  documentation (e.g. why the database port shouldn't be published in
  real production, even though it is in this dev setup)
- **Debugging and root-cause skills**, evidenced by real bugs found and
  documented during development, not just clean final code
- **Communication ability**: runbooks, an observability reference doc,
  and an interview-ready explanation of every design decision —
  directly relevant to on-call rotations and cross-team incident
  communication
- **Honest engineering judgment**: a documented "Future Improvements"
  section naming real gaps (no auth, no real alerting pipeline, no
  CI/CD) rather than overselling what exists
