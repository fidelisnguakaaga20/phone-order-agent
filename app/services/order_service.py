from __future__ import annotations

import json
from typing import Tuple

from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.order import Order, OrderStatus
from app.models.order_event import OrderEvent

from app.services.menu_service import load_menu, menu_lookup
from app.services.order_extraction import extract_from_text
from app.services.whatsapp_service import send_whatsapp_message, build_order_summary_message
from app.services.email_service import send_order_email


# =========================================================
# Helpers
# =========================================================

def _normalize_phone(phone: str) -> str:
    phone = (phone or "").strip()
    # /// Twilio WhatsApp inbound often comes as "whatsapp:+E164"
    if phone.startswith("whatsapp:"):
        phone = phone.replace("whatsapp:", "", 1).strip()
    return phone


def _log_event(db: Session, order_id: int, event_type: str, payload: dict | None = None) -> None:
    db.add(
        OrderEvent(
            order_id=order_id,
            event_type=event_type,
            payload=(json.dumps(payload) if payload else None),
        )
    )
    db.commit()


# =========================================================
# Customer
# =========================================================

def get_or_create_customer(db: Session, phone_number: str) -> Customer:
    phone_number = _normalize_phone(phone_number)
    if not phone_number:
        raise ValueError("phone_number is required")

    customer = db.query(Customer).filter(Customer.phone_number == phone_number).first()
    if customer:
        return customer

    customer = Customer(phone_number=phone_number)
    db.add(customer)
    db.commit()
    db.refresh(customer)
    return customer


# =========================================================
# Draft Creation
# =========================================================

def create_draft_order(db: Session, customer: Customer) -> Order:
    order = Order(customer_id=customer.id, status=OrderStatus.DRAFT)
    db.add(order)
    db.commit()
    db.refresh(order)

    _log_event(db, order.id, "ORDER_DRAFT_CREATED")
    return order


def update_draft_from_extraction(
    db: Session,
    order: Order,
    extracted,
    menu_prices: dict[str, int],
) -> dict:

    total_cents = 0
    for it in extracted.items:
        total_cents += int(menu_prices[it.name]) * int(it.qty)

    order.address = extracted.address
    order.payment_method = extracted.payment_method
    order.total_cents = total_cents

    db.add(order)
    db.commit()

    payload = {
        "items": [it.model_dump() for it in extracted.items],
        "address": extracted.address,
        "payment_method": extracted.payment_method,
        "total_cents": total_cents,
    }

    _log_event(db, order.id, "ORDER_EXTRACTED", payload)
    return payload


# =========================================================
# Stage 4 – WhatsApp Isolation
# =========================================================

def get_latest_draft_for_phone(db: Session, phone_number: str) -> Order | None:
    phone_number = _normalize_phone(phone_number)
    if not phone_number:
        return None

    customer = db.query(Customer).filter(Customer.phone_number == phone_number).first()
    if not customer:
        return None

    return (
        db.query(Order)
        .filter(
            Order.customer_id == customer.id,
            Order.status == OrderStatus.DRAFT,
        )
        .order_by(Order.id.desc())
        .first()
    )


def cancel_order(db: Session, order: Order) -> tuple[bool, str]:

    if order.status == OrderStatus.CANCELLED:
        return True, "Already cancelled."

    if order.status == OrderStatus.CONFIRMED:
        return False, "Order already confirmed."

    if order.status != OrderStatus.DRAFT:
        return False, "Order not in a cancellable state."

    order.status = OrderStatus.CANCELLED
    db.add(order)
    db.commit()

    _log_event(db, order.id, "ORDER_CANCELLED", {"order_id": order.id})

    return True, "Cancelled. No order was placed."


# =========================================================
# Stage 5 – Confirm + Email (Idempotent)
# =========================================================

def confirm_order(db: Session, order: Order) -> tuple[bool, str]:
    """
    Idempotent confirm:
    - Only DRAFT -> CONFIRMED
    - Email sent only once
    """

    if order.status == OrderStatus.CONFIRMED:
        return True, "Already confirmed."

    if order.status == OrderStatus.CANCELLED:
        return False, "Order already cancelled."

    if order.status != OrderStatus.DRAFT:
        return False, "Order not in a confirmable state."

    order.status = OrderStatus.CONFIRMED
    db.add(order)
    db.commit()

    _log_event(db, order.id, "ORDER_CONFIRMED", {"order_id": order.id})

    # /// Idempotency guard for email
    existing_email_event = (
        db.query(OrderEvent)
        .filter(
            OrderEvent.order_id == order.id,
            OrderEvent.event_type == "EMAIL_SENT",
        )
        .first()
    )

    if existing_email_event:
        return True, "Confirmed. Email already sent."

    payload = {
        "order_id": order.id,
        "customer_id": order.customer_id,
        "address": order.address,
        "payment_method": order.payment_method,
        "total_cents": order.total_cents,
    }

    ok, info = send_order_email(payload)

    _log_event(
        db,
        order.id,
        "EMAIL_SENT",
        {"ok": ok, "info": info},
    )

    return True, "Confirmed. Thank you! Your order has been placed."


# =========================================================
# WhatsApp Reply Handler
# =========================================================

def handle_whatsapp_reply(db: Session, from_number: str, body: str) -> tuple[bool, str]:

    from_number_norm = _normalize_phone(from_number)
    text = (body or "").strip().upper()

    order = get_latest_draft_for_phone(db, from_number_norm)
    if not order:
        return False, "No pending draft order found for this number."

    if text == "YES":
        return confirm_order(db, order)

    if text == "NO":
        return cancel_order(db, order)

    return False, "Please reply YES to confirm or NO to cancel."


# =========================================================
# Voice → Draft → WhatsApp Send
# =========================================================

def process_speech_into_draft(
    db: Session,
    phone_number: str,
    speech_text: str,
) -> Tuple[bool, str, dict | None]:

    menu = load_menu()
    prices = menu_lookup(menu)

    extracted, missing = extract_from_text(speech_text, prices)

    if "payment_method" in missing:
        return False, "Missing payment method. Please say: 'pay cash' or 'pay card' or 'pay transfer'.", None

    if "address" in missing:
        return False, "Missing delivery address. Please say: 'deliver to <your address>'.", None

    if "items" in missing:
        return False, "No valid menu items found. Please repeat your order using quantities.", None

    customer = get_or_create_customer(db, phone_number)
    order = create_draft_order(db, customer)
    extracted_payload = update_draft_from_extraction(db, order, extracted, prices)

    data = {
        "order_id": order.id,
        "customer_phone": customer.phone_number,
        "items": extracted_payload["items"],
        "address": extracted_payload["address"],
        "payment_method": extracted_payload["payment_method"],
        "total_cents": extracted_payload["total_cents"],
    }

    # /// Send WhatsApp confirmation message
    msg = build_order_summary_message(data)
    ok_send, sid_or_err = send_whatsapp_message(customer.phone_number, msg)

    _log_event(
        db,
        order.id,
        "WHATSAPP_CONFIRMATION_SENT",
        {"ok": ok_send, "sid_or_err": sid_or_err},
    )

    return True, "Order saved. Please confirm the order from your messaging inbox.", data
