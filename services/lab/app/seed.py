from common.db import SessionLocal
from common.seeding import load

from .models import LabTest


def main() -> None:
    with SessionLocal() as db:
        if not db.query(LabTest).first():
            db.add_all(LabTest(**t) for t in load("lab_tests"))
            db.commit()


if __name__ == "__main__":
    main()
