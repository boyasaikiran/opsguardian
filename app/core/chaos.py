"""
Chaos / failure-simulation state.

This is intentionally a simple in-memory singleton -- fine for a
single-process demo/portfolio project. A real chaos-engineering tool
(Chaos Monkey, Gremlin) coordinates across many hosts and persists state
externally; that's out of scope here on purpose. The goal of this module
is to let YOU practice diagnosing failures, not to build a chaos platform.
"""
import threading
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ChaosState:
    db_unavailable: bool = False
    high_latency_ms: int = 0
    error_storm_rate: float = 0.0
    slow_query_ms: int = 0
    external_api_failure: bool = False
    disk_usage_percent_override: Optional[float] = None
    memory_hog: list = field(default_factory=list)  # holds allocated bytearrays


_state = ChaosState()
_lock = threading.Lock()


def get_state() -> ChaosState:
    return _state


def reset() -> None:
    with _lock:
        _state.db_unavailable = False
        _state.high_latency_ms = 0
        _state.error_storm_rate = 0.0
        _state.slow_query_ms = 0
        _state.external_api_failure = False
        _state.disk_usage_percent_override = None
        _state.memory_hog.clear()
