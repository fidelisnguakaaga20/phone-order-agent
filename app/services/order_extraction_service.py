from __future__ import annotations

import re
from typing import Dict, Tuple, List

from app.schemas.order_schema import ExtractedOrder, OrderItem


ADDRESS_RE = re.compile(r"\b(deliver to|delivery to|to)\s+(?P<addr>.+?)(?:\s+pay\s+|\s+payment\s+|\s*$)", re.IGNORECASE)
PAY_RE = re.compile(r"\bpay\s+(?P<pay>cash|card|transfer)\b", re.IGNORECASE)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _extract_address(text: str) -> Tuple[str, str]:
    m = ADDRESS_RE.search(text)
    if not m:
        return "", text
    addr = (m.group("addr") or "").strip()
    cleaned = text[: m.start()] + " " + text[m.end():]
    return addr.strip(), cleaned.strip()


def _extract_payment(text: str) -> Tuple[str, str]:
    m = PAY_RE.search(text)
    if not m:
        return "", text
    pay = (m.group("pay") or "").strip()
    cleaned = text[: m.start()] + " " + text[m.end():]
    return pay.strip(), cleaned.strip()


def _extract_items(text: str, price_lookup: Dict[str, int]) -> List[OrderItem]:
    items: List[OrderItem] = []

    # Match patterns like: "2 pepperoni pizza", "1 coke"
    for name in price_lookup.keys():
        # allow optional plural "pizzas", "cokes"
        pattern = re.compile(rf"(?P<qty>\d+)\s+{re.escape(name)}s?\b", re.IGNORECASE)
        for m in pattern.finditer(text):
            qty = int(m.group("qty"))
            items.append(OrderItem(name=name, qty=qty))

    # De-duplicate by name (sum qty)
    merged: Dict[str, int] = {}
    for it in items:
        merged[it.name] = merged.get(it.name, 0) + it.qty

    return [OrderItem(name=n, qty=q) for n, q in merged.items()]


def extract_order_strict(speech_text: str, price_lookup: Dict[str, int]) -> ExtractedOrder:
    """
    Strict extraction:
      - only menu items in price_lookup
      - qty must be int >= 1
      - must include address + payment_method
    """
    text = _normalize(speech_text)

    address, rest = _extract_address(text)
    payment, rest2 = _extract_payment(rest)

    items = _extract_items(rest2, price_lookup)

    if not items:
        raise ValueError("No valid menu items found. Please repeat your order using quantities (e.g., '2 pepperoni pizza and 1 coke').")

    if not address:
        raise ValueError("Missing delivery address. Please say: 'deliver to <your address>'.")

    if not payment:
        raise ValueError("Missing payment method. Please say: 'pay cash' or 'pay card' or 'pay transfer'.")

    return ExtractedOrder(items=items, address=address, payment_method=payment)


def calculate_total_cents(extracted: ExtractedOrder, price_lookup: Dict[str, int]) -> int:
    total = 0
    for it in extracted.items:
        price = price_lookup.get(it.name)
        if price is None:
            raise ValueError(f"Invalid menu item: {it.name}")
        total += int(price) * int(it.qty)
    return int(total)
