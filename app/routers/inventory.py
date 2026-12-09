"""
Deliberately in-memory for now -- inventory isn't the point of this
project, incident response is. This is enough to generate a third,
distinct traffic pattern for the /metrics dashboards without spending
engineering time on a feature that isn't resume-relevant.
"""
from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/inventory", tags=["inventory"])

_STOCK = {"sku-widget-1": 42, "sku-widget-2": 0, "sku-gadget-1": 17}


@router.get("/{sku}")
def get_stock(sku: str):
    if sku not in _STOCK:
        raise HTTPException(status_code=404, detail=f"SKU '{sku}' not found")
    return {"sku": sku, "quantity": _STOCK[sku], "in_stock": _STOCK[sku] > 0}
