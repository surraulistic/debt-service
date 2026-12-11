from datetime import datetime

from sqlalchemy.orm import Session

from db.models import RefreshToken, User, UserSettings


def create_account(
    session: Session,
    *,
    name: str,
    email: str,
    password_hash: str,
    refresh_token_hash: str,
    refresh_expires_at: datetime,
) -> User:
    user = User(name=name, email=email, password_hash=password_hash)
    session.add(user)
    session.flush()
    session.add_all(
        [
            UserSettings(user_id=user.id),
            RefreshToken(
                user_id=user.id,
                token_hash=refresh_token_hash,
                expires_at=refresh_expires_at,
            ),
        ]
    )
    return user
