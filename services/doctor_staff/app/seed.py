from datetime import datetime

from common.db import SessionLocal
from common.seeding import load

from .main import HOSPITAL_TZ, generate_slots
from .models import Department, Doctor


def main() -> None:
    with SessionLocal() as db:
        if not db.query(Department).first():
            db.add_all(Department(**d) for d in load("departments"))
            db.flush()
            db.add_all(Doctor(**d) for d in load("doctors"))
            db.flush()
        for doctor in db.query(Doctor).all():  # keeps three weeks of slots open on every start
            generate_slots(db, doctor, datetime.now(HOSPITAL_TZ).date(), 21)
        db.commit()


if __name__ == "__main__":
    main()
