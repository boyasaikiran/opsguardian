"""
This endpoint has a `payment_failure_rate` knob (see config.py) that's
currently 0.0 (never fails). We're NOT wiring up chaos yet -- that's
Phase 6 -- but building the hook in now means Phase 6 doesn't require
touching this file again, just flipping an env var.
"""
import random

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.db.database import get_db
from app.db.models import Order
from app.schemas.orders import OrderOut
from app.core.logging import get_logger
from app.core.metrics import payment_failures_total

router = APIRouter(prefix="/payments", tags=["payments"])
logger = get_logger("payments")


@router.post("/{order_id}", response_model=OrderOut)
def process_payment(order_id: str, db: Session = Depends(get_db)):
    order = db.query(Order).filter(Order.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail=f"Order {order_id} not found")

    if order.status != "pending":
        raise HTTPException(
            status_code=409,
            detail=f"Order {order_id} is '{order.status}', expected 'pending'",
        )

    if random.random() < settings.payment_failure_rate:
        order.status = "failed"
        db.commit()
        payment_failures_total.inc()
        logger.error("payment_failed", extra={"_extra_order_id": order_id})
        raise HTTPException(status_code=402, detail="Payment processing failed")

    order.status = "paid"
    db.commit()
    db.refresh(order)
    logger.info("payment_succeeded", extra={"_extra_order_id": order_id})
    return order
