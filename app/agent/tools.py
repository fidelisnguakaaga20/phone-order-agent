"""
Tools the AI agent can call. The AI never edits the order directly: every change goes
through these functions, which check items against the menu, compute prices from the
menu, and save to the database. Tool results are short plain-text facts for the AI.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from langchain_core.tools import StructuredTool
from sqlalchemy.orm import Session

from app.models.conversation import ConversationSession
from app.models.customer import Customer
from app.models.order import Order, OrderItem, OrderStatus
from app.services.menu_service import find_menu_item, menu_as_text
from app.services.name_matching import name_similarity
from app.services.order_service import create_draft_order, log_event

PAYMENT_METHODS = ("cash", "card", "transfer")


@dataclass
class OrderContext:
    """Everything one conversation turn needs; tools read and update it."""
    db: Session
    customer: Customer
    session: ConversationSession
    menu: dict
    channel: str  # "voice" or "whatsapp"
    awaiting_confirmation: bool = False  # a summary was already sent and is waiting for YES/NO
    review_sent: bool = False          # set when the order summary was sent for YES/NO this turn
    modified: bool = False             # set when anything in the order changed this turn
    name_checked: bool = False         # set once the caller's name was verified or registered
    notes: list[str] = field(default_factory=list)

    def changed(self) -> None:
        """Any change means a previously sent summary is out of date."""
        self.modified = True
        self.review_sent = False
        self.awaiting_confirmation = False

    # --- helpers -------------------------------------------------------------------------
    def order(self, create: bool = True) -> Order | None:
        if self.session.order_id:
            order = self.db.get(Order, self.session.order_id)
            if order and order.status == OrderStatus.DRAFT:
                return order
        if not create:
            return None
        order = create_draft_order(self.db, self.customer)
        self.session.order_id = order.id
        return order

    def recalc(self, order: Order) -> None:
        order.total_cents = sum(i.qty * i.unit_price_cents for i in order.items)
        self.db.add(order)
        self.db.flush()


def money(cents: int) -> str:
    return f"${cents / 100:.2f}"


def order_summary(order: Order | None) -> str:
    if not order or not order.items:
        return "The order is empty."
    lines = [f"{i.qty} x {i.name} ({money(i.qty * i.unit_price_cents)})" for i in order.items]
    lines.append(f"Total: {money(order.total_cents)}")
    lines.append(f"Delivery address: {order.address or 'NOT SET'}")
    lines.append(f"Payment: {order.payment_method or 'NOT SET'}")
    return "\n".join(lines)


def past_orders(db: Session, customer: Customer, limit: int = 3) -> list[Order]:
    return (
        db.query(Order)
        .filter(Order.customer_id == customer.id, Order.status == OrderStatus.CONFIRMED)
        .order_by(Order.id.desc())
        .limit(limit)
        .all()
    )


def build_tools(ctx: OrderContext) -> list[StructuredTool]:
    def get_menu() -> str:
        """Get the full menu with categories and prices."""
        return menu_as_text(ctx.menu)

    def add_item(item_name: str, quantity: int = 1) -> str:
        """Add a menu item to the current order. Use the item name the customer said; it is matched to the menu."""
        if quantity < 1 or quantity > 50:
            return "Quantity must be between 1 and 50."
        item = find_menu_item(ctx.menu, item_name)
        if not item:
            return f"'{item_name}' is not on the menu. Offer items from the menu instead."
        order = ctx.order()
        for line in order.items:
            if line.name == item["name"]:
                line.qty += quantity
                break
        else:
            order.items.append(OrderItem(name=item["name"], qty=quantity, unit_price_cents=item["price_cents"]))
        ctx.recalc(order)
        ctx.changed()
        return f"Added {quantity} x {item['name']}.\nCurrent order:\n{order_summary(order)}"

    def remove_item(item_name: str, quantity: int = 0) -> str:
        """Remove a menu item from the order. quantity=0 removes all of that item."""
        order = ctx.order(create=False)
        item = find_menu_item(ctx.menu, item_name)
        if not order or not item:
            return f"'{item_name}' is not in the order."
        for line in list(order.items):
            if line.name == item["name"]:
                if quantity <= 0 or quantity >= line.qty:
                    order.items.remove(line)
                else:
                    line.qty -= quantity
                ctx.recalc(order)
                ctx.changed()
                return f"Updated.\nCurrent order:\n{order_summary(order)}"
        return f"'{item['name']}' is not in the order."

    def set_item_quantity(item_name: str, quantity: int) -> str:
        """Set the exact quantity of an item already in the order (0 removes it)."""
        if quantity <= 0:
            return remove_item(item_name, 0)
        order = ctx.order(create=False)
        item = find_menu_item(ctx.menu, item_name)
        if not order or not item:
            return f"'{item_name}' is not in the order."
        for line in order.items:
            if line.name == item["name"]:
                line.qty = quantity
                ctx.recalc(order)
                ctx.changed()
                return f"Updated.\nCurrent order:\n{order_summary(order)}"
        return add_item(item_name, quantity)

    def set_delivery_address(address: str) -> str:
        """Set the delivery address for this order, exactly as the customer confirmed it."""
        address = " ".join((address or "").split())
        if len(address) < 5:
            return "That address looks incomplete. Ask for the full delivery address."
        order = ctx.order()
        order.address = address
        ctx.db.add(order)
        ctx.changed()
        return f"Delivery address set to: {address}"

    def use_saved_address() -> str:
        """Use the delivery address saved on the customer's profile."""
        if not ctx.customer.default_address:
            return "No saved address on file. Ask for the delivery address."
        return set_delivery_address(ctx.customer.default_address)

    def set_payment_method(method: str) -> str:
        """Set the payment method: cash, card or transfer."""
        m = (method or "").strip().lower()
        m = {"pos": "card", "credit card": "card", "debit card": "card", "bank transfer": "transfer"}.get(m, m)
        if m not in PAYMENT_METHODS:
            return "Payment method must be cash, card or transfer."
        order = ctx.order()
        order.payment_method = m
        ctx.db.add(order)
        ctx.changed()
        return f"Payment method set to {m}."

    def check_customer_name(spoken_name: str) -> str:
        """Compare the name the customer gave with the name registered for this phone number (sounds-alike match)."""
        registered = ctx.customer.name
        if not registered:
            return ("No name is registered for this phone number. Confirm the spelling with the customer "
                    "(ask them to spell it if needed), then call register_customer_name.")
        score = name_similarity(spoken_name, registered)
        if score >= 0.85:
            ctx.name_checked = True
            return f"MATCH: the registered name is '{registered}'. Greet them by this name."
        if score >= 0.7:
            return (f"POSSIBLE MATCH: registered name is '{registered}'. Ask: 'Is that {registered}?' "
                    "If yes, treat it as a match by calling confirm_registered_name.")
        return (f"NO MATCH: this phone number is registered to '{registered}'. Ask if they are a different person. "
                "If so, ask them to spell their full name and call register_customer_name.")

    def confirm_registered_name() -> str:
        """Call when the customer confirms they are the person registered on this phone number."""
        ctx.name_checked = True
        return f"Confirmed: customer is {ctx.customer.name}."

    def register_customer_name(full_name: str) -> str:
        """Save the customer's full name (only after they confirmed or spelled it)."""
        full_name = " ".join((full_name or "").split()).title()
        if len(full_name) < 2:
            return "Name is too short. Ask for the full name."
        ctx.customer.name = full_name
        ctx.db.add(ctx.customer)
        ctx.name_checked = True
        ctx.changed()
        return f"Name saved: {full_name}."

    def get_order_history() -> str:
        """List the customer's most recent confirmed orders."""
        orders = past_orders(ctx.db, ctx.customer)
        if not orders:
            return "No previous orders."
        return "\n\n".join(f"Order #{o.id}:\n{order_summary(o)}" for o in orders)

    def repeat_last_order() -> str:
        """Copy the items (and address/payment) of the customer's last confirmed order into the current order."""
        last = next(iter(past_orders(ctx.db, ctx.customer, 1)), None)
        if not last:
            return "No previous order to repeat."
        order = ctx.order()
        order.items.clear()
        for line in last.items:
            item = find_menu_item(ctx.menu, line.name)
            if item:  # use today's price
                order.items.append(OrderItem(name=item["name"], qty=line.qty, unit_price_cents=item["price_cents"]))
        order.address = order.address or last.address
        order.payment_method = order.payment_method or last.payment_method
        ctx.recalc(order)
        ctx.changed()
        return f"Copied last order.\nCurrent order:\n{order_summary(order)}"

    def view_current_order() -> str:
        """Show the current order with total, address and payment."""
        return order_summary(ctx.order(create=False))

    def send_order_for_confirmation() -> str:
        """
        Call ONLY when items, delivery address, payment method and the customer's name are all known
        and the customer has agreed to the order. Sends the summary for a YES/NO confirmation.
        """
        order = ctx.order(create=False)
        missing = []
        if not order or not order.items:
            missing.append("items")
        if not order or not order.address:
            missing.append("delivery address")
        if not order or not order.payment_method:
            missing.append("payment method")
        if not ctx.customer.name:
            missing.append("customer's full name")
        if missing:
            return "Cannot send yet. Missing: " + ", ".join(missing) + ". Ask the customer for it."
        ctx.review_sent = True
        log_event(ctx.db, order.id, "SENT_FOR_CONFIRMATION", {"channel": ctx.channel})
        return "Summary sent to the customer for YES/NO confirmation.\n" + order_summary(order)

    funcs = [
        get_menu, add_item, remove_item, set_item_quantity, set_delivery_address, use_saved_address,
        set_payment_method, check_customer_name, confirm_registered_name, register_customer_name,
        get_order_history, repeat_last_order, view_current_order, send_order_for_confirmation,
    ]
    return [StructuredTool.from_function(f) for f in funcs]
