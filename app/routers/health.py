"""
Liveness vs Readiness -- a classic SRE/DevOps interview question.

- Liveness: "is the process alive and not deadlocked?" If this fails,
  the orchestrator (Docker/K8s) should RESTART the container. It must
  NOT depend on external systems (DB, downstream APIs) -- otherwise a
  DB outage would cause your app to be needlessly killed and restarted,
  which won't fix the DB and just adds churn.

- Readiness: "can this instance currently serve traffic?" If this fails,
  the orchestrator should STOP ROUTING traffic to this instance but
  should NOT restart it -- the process itself is fine, a dependency
  (like Postgres) just isn't reachable yet/right now.
"""
from fastapi import APIRouter, Depends, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.database import get_db

router = APIRouter(tags=["health"])


@router.get("/health/live")
def liveness():
    return {"status": "alive"}


@router.get("/health/ready")
def readiness(response: Response, db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"status": "ready", "database": "reachable"}
    except Exception as exc:
        response.status_code = 503
        return {"status": "not_ready", "database": "unreachable", "error": str(exc)}
