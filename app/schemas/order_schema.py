from __future__ import annotations
from pydantic import BaseModel, Field

class OrderItem(BaseModel):
    name: str
    qty: int = Field(ge=1)

class ExtractedOrder(BaseModel):
    items: list[OrderItem] = Field(default_factory=list)
    address: str | None = None
    payment_method: str | None = None
