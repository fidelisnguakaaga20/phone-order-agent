"""
Talk to the ordering agent from the terminal, without Twilio (uses the real AI from .env).

  python -m scripts.chat                     # interactive, throwaway in-memory database
  python -m scripts.chat --channel voice     # use the phone-call style of replies
  python -m scripts.chat --db                # use the real database from .env
  python -m scripts.chat --script "hi" "my name is ..." ...   # run a fixed conversation

Nothing is sent to WhatsApp or by email in this tool.
"""
import argparse
import sys
import time


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--phone", default="+15550009999")
    p.add_argument("--channel", choices=["whatsapp", "voice"], default="whatsapp")
    p.add_argument("--db", action="store_true", help="use the real database instead of a throwaway one")
    p.add_argument("--script", nargs="*", help="messages to send in order, instead of typing")
    p.add_argument("--debug", action="store_true", help="print every tool call and agent error")
    args = p.parse_args()

    import logging
    if args.debug:
        logging.basicConfig(level=logging.WARNING, format="       [%(name)s] %(message)s")
        logging.getLogger("agent").setLevel(logging.INFO)

    import app.core.db as dbm
    if not args.db:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from sqlalchemy.pool import StaticPool
        dbm.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        dbm.SessionLocal = sessionmaker(bind=dbm.engine, autoflush=False)

    from app.main import _upgrade_schema
    from app.agent import conversation as conv
    from app.services import order_service
    _upgrade_schema()
    order_service.send_order_email = lambda payload: (True, "email skipped in chat tool")

    db = dbm.SessionLocal()
    if args.channel == "voice":
        print(f"AGENT: {conv.start_call_greeting(db, args.phone)}\n")

    messages = iter(args.script) if args.script is not None else None
    while True:
        if messages is not None:
            text = next(messages, None)
            if text is None:
                break
            print(f"YOU:   {text}")
        else:
            try:
                text = input("YOU:   ")
            except (EOFError, KeyboardInterrupt):
                break
            if text.strip().lower() in ("quit", "exit"):
                break
        t = time.time()
        result = conv.handle_turn(db, args.phone, args.channel, text)
        print(f"AGENT: {result.reply}\n       ({time.time() - t:.1f}s{', summary sent for YES/NO' if result.review_sent else ''})\n")
    db.close()


if __name__ == "__main__":
    sys.exit(main())
