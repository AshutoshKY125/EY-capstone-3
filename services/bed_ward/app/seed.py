from common.db import SessionLocal
from common.seeding import load

from .models import Bed, Ward


def main() -> None:
    with SessionLocal() as db:
        if db.query(Ward).first():
            return
        for ward in load("wards"):
            count = ward.pop("beds")
            db.add(Ward(**ward))
            db.flush()
            db.add_all(Bed(id=f"B-{ward['code'].upper()}-{n:02d}", ward=ward["code"], status="free")
                       for n in range(1, count + 1))
        db.commit()


if __name__ == "__main__":
    main()
