"""
Reliability check for the AI agent with the REAL model from .env (costs only free-tier usage on Groq).

Runs fixed customer conversations several times on a throwaway database and checks the
result in the database (items, address, payment, confirmed), not the AI's wording.

  python -m scripts.eval_agent                     # model from .env, 3 runs per scenario
  python -m scripts.eval_agent --runs 5 --model openai/gpt-oss-120b
"""
import argparse
import os
import time

SCENARIOS = [
    {
        "name": "simple order",
        "messages": ["hi", "John Smith", "J-O-H-N S-M-I-T-H", "one margherita and garlic bread",
                     "deliver to 4 Park Lane, card", "that's all", "yes"],
        "items": {"margherita pizza": 1, "garlic bread": 1}, "address": "4 park lane", "payment": "card",
    },
    {
        "name": "order with a change",
        "messages": ["hello", "Mary Jones", "M-A-R-Y J-O-N-E-S", "two pepperonis and a coke please",
                     "actually make it three pepperonis", "15 Aminu Kano Crescent, Wuse 2", "cash",
                     "no that's everything", "yes"],
        "items": {"pepperoni pizza": 3, "coke": 1}, "address": "15 aminu kano crescent", "payment": "cash",
    },
]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--model", default=None)
    args = p.parse_args()
    if args.model:
        os.environ["LLM_MODEL"] = args.model

    import logging
    logging.disable(logging.CRITICAL)
    import app.core.db as dbm
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    dbm.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    dbm.SessionLocal = sessionmaker(bind=dbm.engine, autoflush=False)

    from app.agent import conversation as conv
    from app.core.config import settings
    from app.main import _upgrade_schema
    from app.models.order import Order, OrderStatus
    from app.services import order_service
    _upgrade_schema()
    order_service.send_order_email = lambda payload: (True, "skipped")

    print(f"Model: {settings.LLM_PROVIDER}/{settings.LLM_MODEL}, {args.runs} runs per scenario\n")
    passed = total = 0
    phone_n = 0
    for sc in SCENARIOS:
        for run in range(1, args.runs + 1):
            phone_n += 1
            phone = f"+1555100{phone_n:04d}"
            db = dbm.SessionLocal()
            t0, errors = time.time(), 0
            for msg in sc["messages"]:
                r = conv.handle_turn(db, phone, "whatsapp", msg)
                if r.reply.startswith("Sorry, I had a problem"):
                    errors += 1
            db.expire_all()
            order = (db.query(Order).join(Order.customer)
                     .filter(Order.customer.has(phone_number=phone)).order_by(Order.id.desc()).first())
            problems = []
            if not order or order.status != OrderStatus.CONFIRMED:
                problems.append(f"not confirmed ({order.status.value if order else 'no order'})")
            if order:
                items = {i.name: i.qty for i in order.items}
                if items != sc["items"]:
                    problems.append(f"items {items}")
                if sc["address"] not in (order.address or "").lower():
                    problems.append(f"address {order.address!r}")
                if order.payment_method != sc["payment"]:
                    problems.append(f"payment {order.payment_method!r}")
            ok = not problems
            passed += ok
            total += 1
            print(f"{'PASS' if ok else 'FAIL'}  {sc['name']:<22} run {run}  {time.time() - t0:5.1f}s  "
                  f"errors={errors}  {'; '.join(problems)}")
            db.close()
    print(f"\n{passed}/{total} conversations ended with the correct confirmed order.")


if __name__ == "__main__":
    main()
