"""
SQLAlchemy exposes 'checkout' and 'checkin' events on the connection pool:
checkout fires when a connection is handed to a request, checkin fires
when it's returned. Hooking these lets us track pool saturation in
real time without polling or guessing.

This is a good example of instrumenting a library that wasn't built with
Prometheus in mind -- most production metrics work is exactly this kind
of "find the extension point and hook it," not writing a metric from
scratch.
"""
from sqlalchemy import event
from sqlalchemy.engine import Engine

from app.core.metrics import db_pool_size, db_pool_connections_in_use


def instrument_connection_pool(engine: Engine) -> None:
    pool = engine.pool

    # SQLite's default pool doesn't expose a fixed size() the same way
    # QueuePool does; guard for that so this works in both dev (SQLite)
    # and prod (Postgres via QueuePool).
    size = getattr(pool, "size", None)
    db_pool_size.set(size() if callable(size) else 1)

    @event.listens_for(engine, "checkout")
    def _on_checkout(dbapi_conn, connection_record, connection_proxy):
        db_pool_connections_in_use.inc()

    @event.listens_for(engine, "checkin")
    def _on_checkin(dbapi_conn, connection_record):
        db_pool_connections_in_use.dec()
