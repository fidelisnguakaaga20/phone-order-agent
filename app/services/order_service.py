"""
Order and customer persistence, confirmation and cancellation.

Functions here only flush; the caller (one conversation turn) commits once at the end.
That keeps each turn atomic and keeps the per-customer row lock held for the whole turn.
"""
from __future__ import annotations

import json

from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.order import Order, OrderStatus
from app.models.order_event import OrderEvent
from app.services.email_service import send_order_email


def normalize_phone(phone: str) -> str:
    """Twilio sends 'whatsapp:+E164' for WhatsApp and '+E164' for voice; store '+E164'."""
    phone = (phone or "").strip()
    if phone.startswith("whatsapp:"):
        phone = phone[len("whatsapp:"):].strip()
    return phone


def log_event(db: Session, order_id: int, event_type: str, payload: dict | None = None) -> None:
    db.add(OrderEvent(order_id=order_id, event_type=event_type, payload=json.dumps(payload) if payload else None))
    db.flush()


def get_or_create_customer(db: Session, phone_number: str) -> Customer:
    phone_number = normalize_phone(phone_number)
    if not phone_number:
        raise ValueError("phone_number is required")
    customer = db.query(Customer).filter(Customer.phone_number == phone_number).first()
    if customer:
        return customer
    customer = Customer(phone_number=phone_number)
    db.add(customer)
    db.flush()
    return customer


def create_draft_order(db: Session, customer: Customer) -> Order:
    order = Order(customer_id=customer.id, status=OrderStatus.DRAFT)
    db.add(order)
    db.flush()
    log_event(db, order.id, "ORDER_DRAFT_CREATED")
    return order


def cancel_order(db: Session, order: Order) -> tuple[bool, str]:
    if order.status == OrderStatus.CANCELLED:
        return True, "Already cancelled."
    if order.status != OrderStatus.DRAFT:
        return False, "Order already confirmed."
    order.status = OrderStatus.CANCELLED
    db.add(order)
    log_event(db, order.id, "ORDER_CANCELLED")
    return True, "Cancelled."


def confirm_order(db: Session, order: Order) -> tuple[bool, str]:
    """DRAFT -> CONFIRMED (idempotent). The email is sent separately by send_confirmation_email."""
    if order.status == OrderStatus.CONFIRMED:
        return True, "Already confirmed."
    if order.status != OrderStatus.DRAFT:
        return False, "Order already cancelled."
    order.status = OrderStatus.CONFIRMED
    db.add(order)
    log_event(db, order.id, "ORDER_CONFIRMED")
    return True, "Confirmed."


def order_to_payload(order: Order) -> dict:
    """Full order data used for the restaurant email (text + JSON file)."""
    customer = order.customer
    return {
        "order_id": order.id,
        "status": order.status.value if hasattr(order.status, "value") else str(order.status),
        "customer_id": order.customer_id,
        "customer_name": customer.name if customer else None,
        "customer_phone": customer.phone_number if customer else None,
        "items": [
            {"name": it.name, "qty": it.qty, "unit_price_cents": it.unit_price_cents}
            for it in order.items
        ],
        "address": order.address,
        "payment_method": order.payment_method,
        "total_cents": order.total_cents,
        "created_at": order.created_at.isoformat() if order.created_at else None,
    }


def send_confirmation_email(db: Session, order: Order) -> bool:
    """
    Sends the restaurant email at most once per order.
    Only a successful send is recorded as EMAIL_SENT; failures are recorded as
    EMAIL_FAILED so the email can be retried later instead of being lost.
    """
    already_sent = (
        db.query(OrderEvent)
        .filter(OrderEvent.order_id == order.id, OrderEvent.event_type == "EMAIL_SENT")
        .first()
    )
    if already_sent:
        return True
    ok, info = send_order_email(order_to_payload(order))
    log_event(db, order.id, "EMAIL_SENT" if ok else "EMAIL_FAILED", {"info": info})
    return ok
