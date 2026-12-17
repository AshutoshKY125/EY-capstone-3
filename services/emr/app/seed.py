from common.context import new_id
from common.db import SessionLocal
from common.seeding import load

from .models import Allergy


def main() -> None:
    with SessionLocal() as db:
        if not db.query(Allergy).first():
            db.add_all(Allergy(id=new_id("AL"), **a) for a in load("allergies"))
            db.commit()


if __name__ == "__main__":
    main()
