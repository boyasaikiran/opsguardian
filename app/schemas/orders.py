from datetime import datetime
from pydantic import BaseModel, ConfigDict


class OrderCreate(BaseModel):
    # Intentionally empty for now: creating an order doesn't require input
    # yet (Phase 3 will add order_items). Kept as its own model so adding
    # fields later doesn't change the API contract shape.
    pass


class OrderOut(BaseModel):
    id: str
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
