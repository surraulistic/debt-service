from datetime import datetime

from sqlalchemy import func, select, update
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


def lock_account_by_email(session: Session, email: str) -> User | None:
    statement = select(User).where(func.lower(User.email) == email).with_for_update()
    return session.scalar(statement)


def lock_account_by_id(session: Session, user_id: int) -> User | None:
    return session.get(User, user_id, with_for_update=True)


def find_refresh_token_user_id(session: Session, token_hash: str) -> int | None:
    return session.scalar(
        select(RefreshToken.user_id).where(RefreshToken.token_hash == token_hash)
    )


def revoke_active_refresh_token(
    session: Session,
    token_hash: str,
    *,
    user_id: int | None = None,
    session_id: int | None = None,
) -> int | None:
    statement = update(RefreshToken).where(
        RefreshToken.token_hash == token_hash,
        RefreshToken.revoked_at.is_(None),
        RefreshToken.expires_at > func.clock_timestamp(),
    )
    if user_id is not None:
        statement = statement.where(RefreshToken.user_id == user_id)
    if session_id is not None:
        statement = statement.where(RefreshToken.id == session_id)

    return session.scalar(
        statement.values(revoked_at=func.clock_timestamp()).returning(
            RefreshToken.user_id
        )
    )


def create_refresh_token(
    session: Session, *, user_id: int, token_hash: str, expires_at: datetime
) -> int:
    token = RefreshToken(user_id=user_id, token_hash=token_hash, expires_at=expires_at)
    session.add(token)
    session.flush()
    return token.id


def is_active_refresh_session(session: Session, user_id: int, session_id: int) -> bool:
    statement = select(RefreshToken.id).where(
        RefreshToken.id == session_id,
        RefreshToken.user_id == user_id,
        RefreshToken.revoked_at.is_(None),
        RefreshToken.expires_at > func.clock_timestamp(),
    )
    return session.scalar(statement) is not None


def revoke_all_sessions(session: Session, user_id: int) -> None:
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=func.clock_timestamp())
    )
