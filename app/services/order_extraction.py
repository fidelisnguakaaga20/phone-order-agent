from __future__ import annotations

import re
from typing import Tuple, List

from app.schemas.order_schema import ExtractedOrder, OrderItem

PAYMENT_KEYWORDS = {
    "cash": "cash",
    "card": "card",
    "transfer": "transfer",
}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def _extract_payment(text: str) -> str | None:
    t = _norm(text)
    # e.g. "pay cash", "pay with card", "cash"
    for k, v in PAYMENT_KEYWORDS.items():
        if re.search(rf"\bpay\b.*\b{k}\b", t) or re.search(rf"\b{k}\b", t):
            return v
    return None


def _extract_address(text: str) -> str | None:
    t = _norm(text)
    # simple: "deliver to 12 main street" / "to 12 main street"
    m = re.search(r"(deliver to|to)\s+(.+)$", t)
    if m:
        addr = m.group(2).strip()
        # stop if it contains payment phrase
        addr = re.sub(r"\bpay\b.*$", "", addr).strip()
        return addr or None
    return None


def _extract_items(text: str, menu_prices: dict[str, int]) -> list[OrderItem]:
    t = _norm(text)

    items: list[OrderItem] = []
    # pattern like "2 pepperoni pizza", "1 coke"
    for name in menu_prices.keys():
        # allow "pizza" names with spaces
        pattern = rf"\b(\d+)\s+{re.escape(name)}\b"
        for m in re.finditer(pattern, t):
            qty = int(m.group(1))
            items.append(OrderItem(name=name, qty=qty))

    # merge duplicates
    merged: dict[str, int] = {}
    for it in items:
        merged[it.name] = merged.get(it.name, 0) + it.qty

    return [OrderItem(name=k, qty=v) for k, v in merged.items()]


def extract_from_text(text: str, menu_prices: dict[str, int]) -> Tuple[ExtractedOrder, List[str]]:
    items = _extract_items(text, menu_prices)
    address = _extract_address(text)
    payment_method = _extract_payment(text)

    missing: list[str] = []
    if not items:
        missing.append("items")
    if not address:
        missing.append("address")
    if not payment_method:
        missing.append("payment_method")

    return ExtractedOrder(items=items, address=address, payment_method=payment_method), missing
