from pwdlib import PasswordHash
from sqlalchemy.orm import Session

from config import DEFAULT_ADMIN_EMAIL, DEFAULT_ADMIN_NAME, DEFAULT_ADMIN_PASSWORD
from models import User

password_hash = PasswordHash.recommended()


def seed_default_admin(db: Session) -> None:
    if not DEFAULT_ADMIN_EMAIL and not DEFAULT_ADMIN_PASSWORD:
        return
    if not DEFAULT_ADMIN_EMAIL or not DEFAULT_ADMIN_PASSWORD:
        raise RuntimeError(
            "DEFAULT_ADMIN_EMAIL and DEFAULT_ADMIN_PASSWORD must be set together"
        )

    admin = db.query(User).filter(User.email == DEFAULT_ADMIN_EMAIL).first()
    if admin:
        return

    db.add(
        User(
            name=DEFAULT_ADMIN_NAME,
            email=DEFAULT_ADMIN_EMAIL,
            password_hash=password_hash.hash(DEFAULT_ADMIN_PASSWORD),
            role="admin",
        )
    )

    db.commit()
