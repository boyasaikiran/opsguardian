"""
Database connection layer.

Note on database_url: it defaults to SQLite so you can develop/test this
module without Docker running. When we bring in docker-compose (Phase 3),
DATABASE_URL will be overridden with the real Postgres connection string,
e.g. postgresql://opsguardian:password@db:5432/opsguardian
"""
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker, declarative_base

from app.config import settings
from app.core.chaos import get_state

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(settings.database_url, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    """FastAPI dependency: yields a DB session, always closes it after.

    Phase 6: when chaos.db_unavailable is set, this raises immediately
    instead of ever touching the real database -- simulating what your
    application actually experiences during a DB outage (every query
    fails) without needing to literally take Postgres down.
    """
    if get_state().db_unavailable:
        raise OperationalError(
            "SELECT 1", {}, Exception("simulated: database unavailable (chaos mode)")
        )

    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
