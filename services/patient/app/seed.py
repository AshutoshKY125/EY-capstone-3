from datetime import date

from common.context import utcnow
from common.db import SessionLocal
from common.seeding import load

from .models import Patient


def main() -> None:
    with SessionLocal() as db:
        if db.query(Patient).first():
            return
        for row in load("patients"):
            row["date_of_birth"] = date.fromisoformat(row["date_of_birth"])
            db.add(Patient(**row, consent=True, consent_at=utcnow(), created_at=utcnow()))
        db.commit()


if __name__ == "__main__":
    main()
