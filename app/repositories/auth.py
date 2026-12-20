from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from db.models import RefreshToken, User, UserSettings


def create_account(
    session: Session,
    *,
    name: str,
    email: str,
    password_hash: str,
) -> User:
    user = User(name=name, email=email, password_hash=password_hash)
    session.add(user)
    session.flush()
    session.add(UserSettings(user_id=user.id))
    return user


def find_account_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(func.lower(User.email) == email))


def create_refresh_token(
    session: Session, *, user_id: int, token_hash: str, expires_at: datetime
) -> None:
    session.add(
        RefreshToken(user_id=user_id, token_hash=token_hash, expires_at=expires_at)
    )
