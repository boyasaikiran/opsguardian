import random
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db.models import Order
from app.schemas.orders import OrderOut
from app.core.logging import get_logger
from app.core.metrics import db_query_duration_seconds
from app.core.chaos import get_state

router = APIRouter(prefix="/orders", tags=["orders"])
logger = get_logger("orders")


@router.post("", response_model=OrderOut, status_code=201)
def create_order(db: Session = Depends(get_db)):
    chaos = get_state()

    # Phase 6: "500 error storm" simulation. Applied here rather than
    # globally so you can reason about blast radius -- in a real outage,
    # errors are rarely literally 100% of ALL traffic; a partial storm
    # affecting specific endpoints is the more realistic (and more
    # interesting to diagnose) case.
    if random.random() < chaos.error_storm_rate:
        logger.error("simulated_error_storm", extra={"_extra_path": "/orders"})
        raise HTTPException(status_code=500, detail="Internal server error (simulated)")

    order = Order(id=str(uuid.uuid4()), status="pending")

    start = time.perf_counter()
    db.add(order)
    db.commit()
    db.refresh(order)
    db_query_duration_seconds.labels(operation="insert_order").observe(time.perf_counter() - start)

    logger.info("order_created", extra={"_extra_order_id": order.id})
    return order


@router.get("/{order_id}", response_model=OrderOut)
def get_order(order_id: str, db: Session = Depends(get_db)):
    chaos = get_state()

    # Phase 6: "slow query" simulation -- injected specifically around
    # the DB call, not the whole request, so the request's own overhead
    # (validation, serialization) stays fast and the slowness you'd see
    # in a dashboard is attributable specifically to db_query_duration_seconds,
    # not http_request_duration_seconds alone. That distinction is exactly
    # what "slow query" root-cause diagnosis looks like in practice.
    if chaos.slow_query_ms > 0:
        time.sleep(chaos.slow_query_ms / 1000)

    start = time.perf_counter()
    order = db.query(Order).filter(Order.id == order_id).first()
    db_query_duration_seconds.labels(operation="select_order").observe(time.perf_counter() - start)

    if order is None:
        # Explicit 404 with a clear message -- validation/error handling
        # the spec asked for isn't optional polish, it's what separates
        # a toy API from a production one.
        raise HTTPException(status_code=404, detail=f"Order {order_id} not found")
    return order


@router.get("", response_model=list[OrderOut])
def list_orders(db: Session = Depends(get_db)):
    return db.query(Order).order_by(Order.created_at.desc()).limit(100).all()


@router.post("/{order_id}/ship")
def ship_order(order_id: str, db: Session = Depends(get_db)):
    """
    Phase 6: "external API failure" simulation. Represents calling a
    third-party shipping provider -- a dependency you don't control and
    can't fix directly, only detect and handle gracefully (retry, queue,
    degrade). This is a distinct failure category from our OWN database
    or code failing.
    """
    order = db.query(Order).filter(Order.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail=f"Order {order_id} not found")

    if get_state().external_api_failure:
        logger.error("shipping_provider_unreachable", extra={"_extra_order_id": order_id})
        raise HTTPException(status_code=502, detail="Shipping provider unreachable (simulated)")

    order.status = "shipped"
    db.commit()
    logger.info("order_shipped", extra={"_extra_order_id": order_id})
    return {"order_id": order_id, "status": "shipped"}
