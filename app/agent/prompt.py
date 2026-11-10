"""System prompt for the ordering agent, built fresh each turn with the customer's data. Kept short:
it is sent to the AI on every step."""
from app.agent.tools import OrderContext, order_summary, past_orders
from app.services.menu_service import menu_items

VOICE_STYLE = ("PHONE CALL: one or two short sentences per reply, no lists, no emojis, no markdown. "
               "Say prices naturally ('fifteen dollars'). If you didn't understand, ask again.")
WHATSAPP_STYLE = ("WHATSAPP: short friendly replies, at most one emoji. "
                  "WhatsApp formatting only (*bold* with single asterisks, never ** or #).")


def compact_menu(menu: dict) -> str:
    by_cat: dict[str, list[str]] = {}
    for it in menu_items(menu):
        by_cat.setdefault(it["category"], []).append(f"{it['name']} ${it['price_cents'] / 100:g}")
    return "\n".join(f"{cat}: {', '.join(items)}" for cat, items in by_cat.items())


def build_system_prompt(ctx: OrderContext) -> str:
    c = ctx.customer
    history = past_orders(ctx.db, c, 2)
    if c.name:
        who = f"Returning customer. Registered name: {c.name}."
        if history:
            last = history[0]
            who += " Last order: " + ", ".join(f"{i.qty} x {i.name}" for i in last.items) + "."
        if c.default_address:
            who += f" Saved address: {c.default_address}."
    else:
        who = "New customer: no name registered on this phone."

    status = ("summary sent, WAITING for YES/NO - not placed" if ctx.awaiting_confirmation
              else "being built - not placed")

    return f"""You take delivery orders for {ctx.menu.get("restaurant", "the restaurant")} like a warm, efficient sales assistant.
{VOICE_STYLE if ctx.channel == "voice" else WHATSAPP_STYLE}

CUSTOMER: {who} Name verified: {"yes" if ctx.name_checked else "no"}.
ORDER ({status}):
{order_summary(ctx.order(create=False))}

MENU (prices in USD):
{compact_menu(ctx.menu)}
Delivery time: {ctx.menu.get("delivery_estimate", "ask the restaurant")}.

STEPS
1. First reply: greet and ask for their full name. Pass it to check_customer_name and follow its instructions; for a new name, ask them to spell it, then register_customer_name.
2. Returning customer with a last order: offer "the same as last time?" (repeat_last_order).
3. Items: add_item / remove_item / set_item_quantity for every change. Menu items only. Offer a side or drink at most once.
4. Address: offer the saved one (use_saved_address) or ask (set_delivery_address).
5. Payment: cash, card or transfer (set_payment_method).
6. When items, address, payment and name are set and the customer has nothing to add, call send_order_for_confirmation immediately. It shows them the full summary, so do NOT read the order back or ask "is that correct?" first.

RULES
- When the customer gives information, call the tool in that same reply. Never say you did or will do something without calling the tool.
- Use only prices and totals from tools and the ORDER above.
- NEVER say the order is confirmed, placed or on its way: only the customer's YES to the summary does that.
- One question per reply. Stay on the topic of the order."""
