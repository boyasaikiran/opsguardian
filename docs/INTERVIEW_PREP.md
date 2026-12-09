# OpsGuardian — Interview Prep (30 Questions)

Every answer below references something you actually built. Don't
memorize these verbatim — know the underlying reasoning well enough to
explain it in your own words, because a good interviewer will follow up.

---

## FastAPI

**1. Why FastAPI over Flask or Django for this project?**
Native async support, automatic OpenAPI docs (`/docs`, used constantly
while building this), and Pydantic-based validation baked in rather than
bolted on. For an observability-focused project specifically, FastAPI's
middleware and dependency-injection systems made it straightforward to
put request-ID assignment, timing, and metrics collection in one place
(`app/core/middleware.py`) that every endpoint gets automatically,
instead of repeating instrumentation code in every handler.

**2. How does FastAPI's dependency injection work, and where did you use it?**
`Depends()` declares that a path function needs something before it
runs; FastAPI calls the dependency, and if it's a generator (like
`get_db()` in `app/db/database.py`), everything before the `yield` runs
first, the yielded value is injected, and everything after `yield` runs
after the response — that's how DB sessions get closed reliably even if
the handler raises. I also used dependency *overrides* in tests
(`app.dependency_overrides[get_db] = ...`) to inject a broken session
and test the readiness-check failure path without needing a real broken
database.

**3. Does it matter that your endpoints are sync, not async?**
Mostly not, for this project's scale — FastAPI runs sync path functions
in a thread pool automatically, so they don't block the event loop.
Where it *did* matter: the chaos middleware's `high-latency` injection
uses `await asyncio.sleep()` specifically (not `time.sleep()`) because
that code runs inside the async middleware's `dispatch()`, and a
blocking sleep there would freeze the whole event loop for every
concurrent request, not just the one being delayed.

---

## PostgreSQL

**4. Walk me through your incident schema design.**
`incidents` holds facts true once per incident (severity, service,
description, timestamps). Two child tables — `incident_events` (timeline
notes and status changes) and `recovery_events` (concrete actions taken)
— are separate 1-to-many tables rather than repeating columns on
`incidents` itself, avoiding a first-normal-form violation. MTTR is
deliberately *not* a stored column — it's `resolved_at - detected_at`,
computed at query time, so there's exactly one source of truth for
those two timestamps rather than a third value that could drift.

**5. Why native Postgres ENUM types instead of VARCHAR + app-level validation?**
Enforcement at the database level means an invalid status can't be
written even by a bug in a different service, a raw SQL script, or a
future engineer who doesn't know about the app-level check. It's a
small example of defense in depth — the same principle behind not
trusting client-side validation alone.

**6. Explain the composite index on `metrics_snapshots`.**
`Index("service", "recorded_at")` — composite, not two separate
single-column indexes — because the actual access pattern is always
"metrics for service X within a time range," filtering both columns
together. A composite index matches that query shape directly; two
separate indexes would each be less efficient for this specific,
predictable query pattern (Postgres could use one but not combine them
as efficiently as a purpose-built composite).

---

## Docker

**7. Why is Postgres's port published in docker-compose, and would you do that in production?**
It's published (`5432:5432`) purely for local debugging convenience —
connecting a GUI client during development. A real production Postgres
would **not** publish that port; only the `api` container needs to
reach it, over the internal Docker network, using the service name
(`db`) for DNS resolution. This is called out explicitly as a comment
in `docker-compose.yml` — deliberate, not an oversight.

**8. Explain `restart: unless-stopped` and why it mattered for one specific scenario.**
It tells Docker to automatically restart a container that exits, unless
a human explicitly stopped it. This is what makes the "service crash"
chaos scenario (`/chaos/service-crash`, which calls `os._exit(1)`)
actually demonstrate something meaningful — without this policy, the
container would just stay dead, and the whole point of the scenario
(proving your recovery path works, not just detecting the failure) would be lost.

---

## Prometheus

**9. Counter vs Gauge vs Histogram — give an example of each from your project.**
Counter: `http_requests_total` — only increases, resets to 0 on
restart. Gauge: `active_incidents` — goes up when an incident opens,
down when it resolves. Histogram: `http_request_duration_seconds` —
buckets latency observations so `histogram_quantile()` can compute p95/p99
in PromQL, which you can't do with an average (an average hides outliers
completely).

**10. Why label metrics by route template instead of raw path?**
`/orders/{order_id}`, not `/orders/abc-123`. If you label by raw URL,
every unique order ID creates a brand-new Prometheus time series
forever — called a "cardinality explosion," a real and common cause of
Prometheus running out of memory in production. Handled in
`app/core/middleware.py` by reading `request.scope["route"].path`
(the matched template) rather than `request.url.path` (the literal URL).

**11. What's the `up` metric, and how did you use it?**
`up` is auto-generated by Prometheus for every scrape target — `1` if
the last scrape succeeded, `0` if it didn't. It's the standard way to
measure availability without any custom instrumentation. The Executive
dashboard's uptime panel uses `avg_over_time(up{job="opsguardian-api"}[1h]) * 100`.
It's also what actually detects the `service-crash` scenario — during
the ~0.5s the process is dead, `up` genuinely drops to 0 for that scrape.

---

## Grafana

**12. Why does your Incident Management dashboard query Postgres, not Prometheus?**
Prometheus only knows the *current* state since the process started (or
its retention window) — it can't answer "what was the MTTR across all
incidents this month" from history. Postgres has the durable historical
record (Phase 3's schema). The dashboard genuinely mixes two
datasources — Prometheus panels for live state, Postgres panels for
MTTR and severity breakdowns — which is realistic; you pick whichever
datasource actually has the answer, and it's fine for one dashboard to
use both.

**13. How would you set up an alert rule for the error-rate panel?**
Grafana alerting would evaluate the same PromQL used in the panel
(`sum(rate(http_requests_total{status_code=~"5.."}[5m])) / sum(rate(http_requests_total[5m]))`)
against a threshold (e.g. >5%) for a sustained duration (e.g. 2
minutes, to avoid firing on a single noisy scrape), then route the
alert to a notification channel. In this project that's documented as
the next step, not yet wired to a real Alertmanager pipeline — see the
README's "Future Improvements."

---

## Logging

**14. Why structured JSON logs instead of plain text?**
JSON logs are machine-queryable once shipped to something like
Loki/ELK — "show me every log where `status_code=500` AND
`path=/payments` in the last 10 minutes" isn't reliably possible against
free-text lines. Every log line also carries `request_id`, which is
what makes correlating a single request across multiple log statements
(and eventually to a metric spike) possible at all.

**15. Explain how request_id correlation works using ContextVar.**
`ContextVar` (in `app/core/logging.py`) is per-request-safe under async
concurrency — a regular global variable would leak one request's ID
into a concurrently-running request's logs. The middleware sets it at
the start of `dispatch()`, every `logger.info()` call downstream reads
it via the custom `JSONFormatter`, and it's reset at the end of the
request.

**16. What's the cardinality risk, and how did you avoid it in logging too?**
Same principle as metric labels (see Q10) — logging every unique order
ID as a top-level structured *field* is fine (logs aren't
aggregated/indexed by cardinality the way Prometheus time series are),
but if you were to build a metric or log-based alert keyed on something
high-cardinality (like raw user IDs), you'd hit the same explosion
problem. This is why `active_incidents` is labeled by `severity` (4
possible values) and not by, say, incident ID.

---

## Monitoring (end-to-end)

**17. Walk me through what happens when a request hits `/orders`.**
`ObservabilityMiddleware.dispatch()` runs first: assigns a `request_id`,
starts a timer, checks the `high-latency` chaos flag. The request
proceeds to `orders.create_order()`, which checks the `error-storm`
chaos flag, then does the DB insert (timed separately via
`db_query_duration_seconds`). Back in middleware's `finally` block: the
route template is resolved, `X-Request-ID` header is attached,
`http_requests_total` and `http_request_duration_seconds` are recorded,
and a structured JSON log line is emitted — all before the response
actually leaves the process.

**18. How did you instrument the SQLAlchemy connection pool, and why?**
Using SQLAlchemy's `checkout`/`checkin` pool events
(`app/core/db_metrics.py`) to increment/decrement a Gauge in real time.
A pool constantly near its max size is an early warning sign of a
connection leak or under-provisioning — catching it as a metric beats
discovering it as a "too many connections" outage.

---

## Incident Response

**19. Walk me through your incident status state machine.**
`OPEN → INVESTIGATING → MITIGATED → RESOLVED`, with an explicit
`ALLOWED_TRANSITIONS` graph in `app/core/incidents.py`. Notably,
`RESOLVED → INVESTIGATING` (reopening) is allowed — a genuinely
common real-world case, an incorrectly-closed incident — but
`RESOLVED → MITIGATED` isn't, because reopening should always go back
through investigation first, not skip straight to a partial-fix state.

**20. How did you close the loop between chaos-triggered failures and real incidents?**
The `/chaos` endpoints call `open_incident_if_not_exists()` /
`auto_resolve_matching()` directly (`app/routers/chaos.py`), using their
own DB session rather than the request-scoped `get_db` dependency —
deliberately, because `get_db` itself raises when `db-unavailable`
chaos is active, which would create a deadlock trying to record the
very incident caused by "the database being unavailable."

**21. What real bug did testing this integration surface?**
Writing the test for the DB-outage auto-incident, I initially tried to
verify the incident existed by calling `GET /incidents` over HTTP —
but with `db-unavailable` still active, *every* DB-backed endpoint
returns 503, including that verification call. Same issue showed up
again live in `scripts/demo_incident.sh`. The fix in both cases: check
the database directly, the way the chaos code itself does. The broader
lesson — an incident tracker that shares infrastructure with what it
monitors can be blind to the very outage it's supposed to track — is
exactly why production alerting systems run on separate infrastructure.

---

## Root Cause Analysis

**22. How would you distinguish "high latency" from "slow query" using your dashboards?**
High latency (chaos scenario #2) is injected in middleware — it
affects every endpoint uniformly, so the API dashboard's per-endpoint
latency panel shows all paths degrading together. Slow query (#7) is
injected specifically around one DB call — only that one endpoint's
latency rises, and critically, `db_query_duration_seconds` for that
specific operation rises while `http_request_duration_seconds` for
*other* paths stays flat. That contrast — one endpoint isolated vs. all
endpoints uniformly affected — is the actual diagnostic signal.

**23. Walk me through diagnosing a 502 vs. a 500 in your system.**
By convention in this codebase: 500 means our own code failed (see the
`error-storm` scenario — an unhandled/injected internal error); 502
means a downstream dependency we called failed (the `ship_order`
handler returns 502 specifically when the simulated shipping provider
is unreachable). That distinction changes the entire recovery approach
— a 500 might mean rolling back a bad deploy; a 502 means you can't fix
the third party at all, so the real work is retries, circuit breakers,
and queuing failed operations for replay.

---

## MTTR

**24. Why is MTTR computed instead of stored?**
It's `resolved_at - detected_at` — fully derivable from two timestamps
that already exist. Storing a third value would create two sources of
truth that could silently drift out of sync if either timestamp is
edited later. It's implemented as a Python `@property` on the
`Incident` model (`mttr_seconds`) for the API response, and as raw SQL
(`AVG(EXTRACT(EPOCH FROM (resolved_at - detected_at)))`) for the Grafana
panel.

**25. What does your MTTR dashboard panel actually show, and where's the data from?**
It queries Postgres directly (not Prometheus — see Q12), averaging
`resolved_at - detected_at` across all resolved incidents. Because it's
a real SQL aggregate against durable data, it reflects the true
historical average, not just whatever's visible in Prometheus's
retention window.

---

## Reliability

**26. Explain liveness vs. readiness and why the distinction matters.**
Liveness (`/health/live`) answers "is the process alive, not
deadlocked?" — if it fails, the orchestrator should **restart** the
container. Readiness (`/health/ready`) answers "can this instance serve
traffic right now?" — checks DB connectivity specifically, and if it
fails, the orchestrator should **stop routing traffic** but NOT restart
(the process itself is fine; a dependency isn't reachable). Conflating
them is a real production mistake: if liveness checked the DB too, a
DB outage would cause every app instance to be needlessly killed and
restarted, which does nothing to fix the DB and just adds churn.

**27. What single point of failure did you discover while building this, and how would production avoid it?**
The incident tracker lives in the same Postgres database as the rest of
the app — so a DB outage makes the incident-tracking system blind to
itself (see Q21). Production systems avoid this by running
alerting/incident infrastructure (PagerDuty, Alertmanager) on
completely separate infrastructure from what they monitor, specifically
so an outage in the monitored system can't also take down your ability
to detect and respond to it.

**28. Why would you never ship the `/chaos` endpoints to real production?**
A runtime endpoint that can inject 500s, kill the process, or simulate
a DB outage is a serious security and reliability liability if it's
reachable in a real deployment — anyone who finds it (or any bug that
exposes it) could take the system down deliberately. It's gated behind
`settings.enable_chaos` (`app/config.py`) specifically so this is a
conscious, documented exception for a training sandbox, not a pattern
to reuse elsewhere. Real chaos engineering tools (Chaos Monkey, Gremlin)
are separate, access-controlled systems, not endpoints on the app itself.

---

## Health Checks

**29. What does your `/health/ready` check actually verify, and what's missing?**
Currently just `SELECT 1` against Postgres — proves the DB connection
works, nothing more. A more thorough version for a real deployment
would also check: connection pool isn't exhausted, any critical
downstream dependencies are reachable, and possibly a lightweight
"can I actually write" check, not just read — some outage modes leave
reads working but writes failing (e.g. a read replica staying up while
the primary is down).

**30. If you added a downstream dependency (a real shipping provider, not the stub), how would you decide whether to include it in readiness?**
Carefully — if `/health/ready` fails whenever a non-critical downstream
dependency is unreachable, you'll take the whole service out of
rotation for a problem that only affects one feature. The general
principle: readiness should reflect whether *this instance* can serve
*its core purpose* — for OpsGuardian, that's Postgres. A non-critical
dependency failing should be handled at the endpoint level (like
`ship_order`'s 502, Q23), not by failing readiness for the whole service.
