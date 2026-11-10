import os
from dotenv import load_dotenv
load_dotenv()

from sqlalchemy import select  # noqa: E402
from app.core.db import SessionLocal, engine, Base  # noqa: E402
from app.models.customer import Customer  # noqa: E402

Base.metadata.create_all(bind=engine)

db = SessionLocal()
try:
    phone = "+2348000000000"
    existing = db.execute(select(Customer).where(Customer.phone_number == phone)).scalar_one_or_none()
    if not existing:
        c = Customer(phone_number=phone, name="Test Customer")
        db.add(c)
        db.commit()
    got = db.execute(select(Customer).where(Customer.phone_number == phone)).scalar_one()
    print("PASS: fetched customer:", {"id": got.id, "phone_number": got.phone_number, "name": got.name})
finally:
    db.close()
