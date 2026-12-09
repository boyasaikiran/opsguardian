from fastapi import FastAPI, Response, Request
from fastapi.responses import JSONResponse
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
from sqlalchemy.exc import OperationalError

from app.config import settings
from app.core.logging import configure_logging, get_logger
from app.core.middleware import ObservabilityMiddleware
from app.core.db_metrics import instrument_connection_pool
from app.db.database import Base, engine
from app.db import models  # noqa: F401  (import ensures models are registered with Base)
from app.routers import health, orders, payments, inventory, incidents

configure_logging(settings.log_level)
instrument_connection_pool(engine)
logger = get_logger("app")

app = FastAPI(title=settings.app_name)
app.add_middleware(ObservabilityMiddleware)

app.include_router(health.router)
app.include_router(orders.router)
app.include_router(payments.router)
app.include_router(inventory.router)
app.include_router(incidents.router)

if settings.enable_chaos:
    from app.routers import chaos

    app.include_router(chaos.router)


@app.exception_handler(OperationalError)
async def db_outage_handler(request: Request, exc: OperationalError):
    # A DB outage should degrade gracefully as 503 Service Unavailable
    # across the whole API, not surface as an unhandled 500 with a stack
    # trace leaking to the client.
    logger.error("database_unavailable", extra={"_extra_path": request.url.path})
    return JSONResponse(
        status_code=503,
        content={"detail": "Service temporarily unavailable: database unreachable"},
    )


@app.on_event("startup")
def on_startup():
    # As of Phase 3, schema changes are managed by Alembic migrations
    # (see migrations/), not create_all(). In dev/test, run:
    #   alembic upgrade head
    # before starting the app or running pytest. We intentionally do NOT
    # auto-apply migrations here -- migrations should be a deliberate,
    # reviewed step (e.g. a CI/CD pipeline step), never something that
    # silently runs on every app restart in production.
    pass


@app.get("/metrics")
def metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
