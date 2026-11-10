from __future__ import annotations

from enum import Enum
from pydantic import BaseModel, Field, field_validator


class PaymentMethod(str, Enum):
    cash = "cash"
    card = "card"
    transfer = "transfer"
    unknown = "unknown"


class OrderItem(BaseModel):
    name: str = Field(min_length=2)
    qty: int = Field(ge=1, le=50)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, v: str) -> str:
        return " ".join(v.strip().lower().split())


class ExtractedOrder(BaseModel):
    items: list[OrderItem] = Field(min_length=1)
    address: str = Field(min_length=5, max_length=200)
    payment_method: PaymentMethod
