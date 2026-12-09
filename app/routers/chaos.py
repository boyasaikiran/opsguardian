"""
Chaos control surface for Phase 6 failure simulations.

Safety notes (read these before using this on a real machine, even a dev
one): memory-spike and cpu-spike are capped in this file specifically so
that experimenting with them can't accidentally take down your dev
machine. service-crash genuinely kills the process on purpose -- that's
the point (to observe Docker's restart policy recover it) -- so only
call it when you're ready to see the container restart.
"""
import os
import threading
import time

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.chaos import get_state, reset
from app.core.metrics import disk_usage_percent_simulated
from app.core.logging import get_logger
from app.db.database import SessionLocal
from app.db.models import IncidentSeverity
from app.core.incidents import open_incident_if_not_exists, auto_resolve_matching

router = APIRouter(prefix="/chaos", tags=["chaos"])
logger = get_logger("chaos")

SERVICE_NAME = "opsguardian-api"

# Hard safety caps -- these are NOT configurable via the API on purpose.
MAX_MEMORY_SPIKE_MB = 256
MAX_CPU_SPIKE_SECONDS = 5.0


def _open_incident(severity: IncidentSeverity, description: str):
    """Auto-open a real incident when a chaos scenario is triggered --
    this is what 'closes the loop' between failure simulation (Phase 6)
    and incident management (Phase 7). Uses its own DB session directly
    (not the get_db dependency) because get_db itself raises when
    chaos.db_unavailable is set -- we'd deadlock trying to record the
    very incident caused by the DB being 'unavailable'.
    """
    db = SessionLocal()
    try:
        open_incident_if_not_exists(db, service=SERVICE_NAME, severity=severity, description=description)
    finally:
        db.close()


def _resolve_incident(description_contains: str, root_cause: str):
    db = SessionLocal()
    try:
        auto_resolve_matching(db, service=SERVICE_NAME, description_contains=description_contains, root_cause=root_cause)
    finally:
        db.close()


@router.get("")
def get_chaos_state():
    s = get_state()
    return {
        "db_unavailable": s.db_unavailable,
        "high_latency_ms": s.high_latency_ms,
        "error_storm_rate": s.error_storm_rate,
        "slow_query_ms": s.slow_query_ms,
        "external_api_failure": s.external_api_failure,
        "disk_usage_percent_override": s.disk_usage_percent_override,
        "memory_hog_mb": sum(len(b) for b in s.memory_hog) // (1024 * 1024),
    }


@router.post("/reset")
def reset_chaos():
    reset()
    disk_usage_percent_simulated.set(0)
    for description in [
        "Database unavailable",
        "Elevated 500 error rate",
        "Disk usage above 90%",
        "Shipping provider unreachable",
    ]:
        _resolve_incident(description, "Chaos state reset")
    logger.info("chaos_reset")
    return {"status": "reset"}


# -- Scenario 1: Database unavailable ------------------------------------
class ToggleIn(BaseModel):
    enable: bool


@router.post("/db-unavailable")
def toggle_db_unavailable(body: ToggleIn):
    get_state().db_unavailable = body.enable
    logger.warning("chaos_db_unavailable", extra={"_extra_enabled": body.enable})
    if body.enable:
        _open_incident(IncidentSeverity.SEV1, "Database unavailable (chaos-triggered)")
    else:
        _resolve_incident("Database unavailable", "Chaos scenario disabled: db-unavailable")
    return {"db_unavailable": body.enable}


# -- Scenario 2: High latency (applies to every request, via middleware) --
class LatencyIn(BaseModel):
    milliseconds: int = Field(ge=0, le=10000)


@router.post("/high-latency")
def set_high_latency(body: LatencyIn):
    get_state().high_latency_ms = body.milliseconds
    logger.warning("chaos_high_latency", extra={"_extra_ms": body.milliseconds})
    return {"high_latency_ms": body.milliseconds}


# -- Scenario 3: Memory spike ----------------------------------------------
class MemoryIn(BaseModel):
    megabytes: int = Field(ge=0, le=MAX_MEMORY_SPIKE_MB)


@router.post("/memory-spike")
def trigger_memory_spike(body: MemoryIn):
    # Allocate and hold a bytearray -- genuinely increases process RSS,
    # visible in `docker stats` and in process_resident_memory_bytes
    # (auto-exposed by prometheus_client's default ProcessCollector).
    block = bytearray(body.megabytes * 1024 * 1024)
    get_state().memory_hog.append(block)
    logger.warning("chaos_memory_spike", extra={"_extra_megabytes": body.megabytes})
    return {"allocated_mb": body.megabytes, "capped_at_mb": MAX_MEMORY_SPIKE_MB}


@router.post("/memory-clear")
def clear_memory_spike():
    get_state().memory_hog.clear()
    logger.info("chaos_memory_cleared")
    return {"status": "cleared"}


# -- Scenario 4: CPU spike --------------------------------------------------
class CpuIn(BaseModel):
    seconds: float = Field(ge=0, le=MAX_CPU_SPIKE_SECONDS)


@router.post("/cpu-spike")
def trigger_cpu_spike(body: CpuIn):
    # Deliberately blocking, bounded busy-loop -- genuinely pins a CPU
    # core, visible in process_cpu_seconds_total and `docker stats`.
    logger.warning("chaos_cpu_spike_start", extra={"_extra_seconds": body.seconds})
    end = time.perf_counter() + body.seconds
    while time.perf_counter() < end:
        pass
    logger.warning("chaos_cpu_spike_end")
    return {"spiked_for_seconds": body.seconds}


# -- Scenario 5: 500 error storm --------------------------------------------
class RateIn(BaseModel):
    rate: float = Field(ge=0.0, le=1.0)


@router.post("/error-storm")
def set_error_storm(body: RateIn):
    get_state().error_storm_rate = body.rate
    logger.warning("chaos_error_storm", extra={"_extra_rate": body.rate})
    if body.rate > 0:
        severity = IncidentSeverity.SEV1 if body.rate >= 0.8 else IncidentSeverity.SEV2
        _open_incident(severity, "Elevated 500 error rate on /orders (chaos-triggered)")
    else:
        _resolve_incident("Elevated 500 error rate", "Chaos scenario disabled: error-storm")
    return {"error_storm_rate": body.rate}


# -- Scenario 6: Slow query --------------------------------------------------
@router.post("/slow-query")
def set_slow_query(body: LatencyIn):
    get_state().slow_query_ms = body.milliseconds
    logger.warning("chaos_slow_query", extra={"_extra_ms": body.milliseconds})
    return {"slow_query_ms": body.milliseconds}


# -- Scenario 7: Disk almost full (simulated metric only) -------------------
class DiskIn(BaseModel):
    percent: float = Field(ge=0.0, le=100.0)


@router.post("/disk-usage")
def set_disk_usage(body: DiskIn):
    get_state().disk_usage_percent_override = body.percent
    disk_usage_percent_simulated.set(body.percent)
    logger.warning("chaos_disk_usage_simulated", extra={"_extra_percent": body.percent})
    if body.percent >= 90:
        _open_incident(IncidentSeverity.SEV2, "Disk usage above 90% (chaos-simulated)")
    else:
        _resolve_incident("Disk usage above 90%", "Chaos scenario disabled: disk-usage")
    return {"disk_usage_percent_simulated": body.percent}


# -- Scenario 8: External API failure ---------------------------------------
@router.post("/external-api-failure")
def toggle_external_api_failure(body: ToggleIn):
    get_state().external_api_failure = body.enable
    logger.warning("chaos_external_api_failure", extra={"_extra_enabled": body.enable})
    if body.enable:
        _open_incident(IncidentSeverity.SEV3, "Shipping provider unreachable (chaos-triggered)")
    else:
        _resolve_incident("Shipping provider unreachable", "Chaos scenario disabled: external-api-failure")
    return {"external_api_failure": body.enable}


# -- Scenario 9 & 10: API timeout and Service crash --------------------------
# These two are documented and demonstrated in docs/INCIDENT_SCENARIOS.md
# via a standalone script (scripts/simulate_timeout.py) and this endpoint,
# rather than a toggle, because they're one-shot events, not sustained
# states:
#   - "API timeout" is demonstrated by calling a downstream stub with an
#     intentionally-too-short client timeout (see scripts/simulate_timeout.py) --
#     there's nothing to "toggle" in the app itself, the timeout behavior
#     already exists in any HTTP client and this project's job is to show
#     you handling it, not fake something that isn't really an app failure.
#   - "Service crash" is triggered here directly, since it needs to
#     happen inside the running process.
@router.post("/service-crash")
def trigger_service_crash():  # pragma: no cover
    # Excluded from coverage deliberately, not by oversight: this handler
    # calls os._exit(1), which would kill the pytest process itself if
    # invoked in a test. It's verified manually instead (see
    # docs/INCIDENT_SCENARIOS.md, scenario 10) by running the real app
    # under docker-compose and confirming the restart policy recovers it.
    logger.critical("chaos_service_crash_triggered")
    # Deliberately NOT auto-resolved -- the process is about to die, so
    # there's no "after" to resolve it in. This incident stays open
    # until a human (you) resolves it via the /incidents API once the
    # container has restarted -- which is realistic: an automated
    # restart fixes the service, but someone still has to close the loop
    # on the incident record.
    _open_incident(IncidentSeverity.SEV1, "Service crashed (chaos-triggered)")

    def _delayed_exit():
        time.sleep(0.5)  # let the HTTP response flush before the process dies
        os._exit(1)

    threading.Thread(target=_delayed_exit, daemon=True).start()
    return {
        "status": "crash triggered",
        "note": "process will exit in 0.5s; Docker's restart policy should bring it back",
    }
