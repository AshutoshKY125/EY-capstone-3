from common.db import SessionLocal
from common.seeding import load

from .models import Drug


def main() -> None:
    with SessionLocal() as db:
        if not db.query(Drug).first():
            db.add_all(Drug(**d) for d in load("drugs"))
            db.commit()


if __name__ == "__main__":
    main()
