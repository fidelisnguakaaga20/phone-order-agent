from __future__ import annotations

import re
from typing import Optional

from app.schemas.order_extraction import ExtractedOrder, PaymentMethod
from app.services.menu_service import MenuService


_QTY_ITEM = re.compile(r"(?P<qty>\d+)\s+(?P<name>[a-zA-Z ]+)", re.IGNORECASE)


def _detect_payment(text: str) -> PaymentMethod:
    t = text.lower()
    if "cash" in t:
        return PaymentMethod.cash
    if "card" in t or "pos" in t:
        return PaymentMethod.card
    if "transfer" in t or "bank" in t:
        return PaymentMethod.transfer
    return PaymentMethod.unknown


def _extract_address(text: str) -> Optional[str]:
    t = text.strip()
    m = re.search(r"(deliver to|delivery to|address is)\s+(?P<addr>.+)$", t, re.IGNORECASE)
    if m:
        return m.group("addr").strip(" .")
    m2 = re.search(r"\bto\s+(?P<addr>.+)$", t, re.IGNORECASE)
    if m2 and len(m2.group("addr").strip()) >= 5:
        return m2.group("addr").strip(" .")
    return None


class OrderExtractor:
    def __init__(self, menu: MenuService):
        self.menu = menu
        self.allowed = menu.allowed_items()

    def extract(self, raw_text: str) -> ExtractedOrder:
        text = " ".join(raw_text.strip().lower().split())
        if not text:
            raise ValueError("Empty order text")

        items = []
        for m in _QTY_ITEM.finditer(text):
            qty = int(m.group("qty"))
            name = " ".join(m.group("name").strip().split())

            # normalize simple plural
            if name.endswith("s"):
                name = name[:-1].strip()

            if name in self.allowed:
                items.append({"name": name, "qty": qty})

        if not items:
            raise ValueError("No valid menu items found")

        address = _extract_address(raw_text)
        if not address:
            raise ValueError("Missing address. Say: 'deliver to <address>'")

        payment = _detect_payment(raw_text)

        return ExtractedOrder(
            items=items,
            address=address,
            payment_method=payment,
        )
