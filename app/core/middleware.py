"""
This middleware is the backbone of the whole observability story:
every single request that hits the app passes through here, gets a
request_id, gets timed, gets logged as structured JSON, and gets
recorded into Prometheus. Nothing downstream has to remember to do this.
"""
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.core.logging import get_logger, request_id_ctx_var
from app.core.chaos import get_state
from app.core.metrics import (
    http_requests_total,
    http_request_duration_seconds,
    http_requests_in_progress,
)

logger = get_logger("access")


import asyncio


class ObservabilityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = str(uuid.uuid4())
        token = request_id_ctx_var.set(request_id)

        # Phase 6: "high latency" failure simulation. Injecting the delay
        # here, in middleware, means it affects EVERY endpoint uniformly --
        # which is realistic for scenarios like network/infra slowness,
        # as opposed to a single slow endpoint (that's the separate
        # "slow query" scenario, injected at the DB layer instead).
        chaos = get_state()
        if chaos.high_latency_ms > 0:
            await asyncio.sleep(chaos.high_latency_ms / 1000)

        # Use the route template ("/orders/{order_id}"), not the raw path
        # ("/orders/123"). Otherwise every unique ID creates a new metric
        # time-series and Prometheus cardinality explodes -- a real
        # production incident category in its own right.
        path_template = request.url.path

        http_requests_in_progress.inc()
        start = time.perf_counter()
        status_code = 500  # assume failure until we know otherwise
        response = None

        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            duration = time.perf_counter() - start

            # Resolve the matched route template if FastAPI found one,
            # so /orders/1 and /orders/2 collapse into /orders/{order_id}
            route = request.scope.get("route")
            if route is not None:
                path_template = route.path

            if response is not None:
                response.headers["X-Request-ID"] = request_id

            http_requests_in_progress.dec()
            http_requests_total.labels(
                method=request.method,
                path=path_template,
                status_code=status_code,
            ).inc()
            http_request_duration_seconds.labels(
                method=request.method, path=path_template
            ).observe(duration)

            logger.info(
                "request_completed",
                extra={
                    "_extra_method": request.method,
                    "_extra_path": path_template,
                    "_extra_status_code": status_code,
                    "_extra_latency_ms": round(duration * 1000, 2),
                },
            )
            request_id_ctx_var.reset(token)
