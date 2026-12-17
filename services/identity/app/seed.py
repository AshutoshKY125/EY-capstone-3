"""Creates the synthetic users: one per persona, every doctor and the first three patients."""
import os

from argon2 import PasswordHasher

from common.db import SessionLocal
from common.seeding import load

from .models import UserAccount


def main() -> None:
    with SessionLocal() as db:
        if db.query(UserAccount).first():
            return
        hasher = PasswordHasher()
        db.add_all(UserAccount(**u, password_hash=hasher.hash(os.environ["DEMO_PASSWORD"]))
                   for u in load("users"))
        db.commit()


if __name__ == "__main__":
    main()
