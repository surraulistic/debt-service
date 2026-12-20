from collections.abc import Iterator
from typing import Annotated, NamedTuple

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.errors import AuthUnavailable, Unauthorized
from app.repositories.auth import is_active_refresh_session
from config import ApiSettings

bearer = HTTPBearer(auto_error=False, scheme_name="BearerAuth")


class AuthenticatedSession(NamedTuple):
    user_id: int
    session_id: int


def get_db_session() -> Iterator[Session]:
    from db.connector import get_session

    yield from get_session()


def get_current_session(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> AuthenticatedSession:
    if credentials is None:
        raise Unauthorized

    secret = ApiSettings().jwt_secret
    key = secret.get_secret_value().encode() if secret is not None else b""
    if len(key) < 32:
        raise AuthUnavailable

    try:
        claims = jwt.decode(
            credentials.credentials,
            key,
            algorithms=["HS256"],
            options={"require": ["sub", "exp", "iat", "sid"]},
        )
        user_id = int(claims["sub"])
        session_id = int(claims["sid"])
    except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError) as error:
        raise Unauthorized from error

    if not (0 < user_id < 2**63 and 0 < session_id < 2**63):
        raise Unauthorized

    # Keep this lookup separate from the transaction of the protected operation.
    from db.connector import SessionLocal

    with SessionLocal() as session:
        if not is_active_refresh_session(session, user_id, session_id):
            raise Unauthorized

    return AuthenticatedSession(user_id, session_id)


def get_current_user_id(
    current: Annotated[AuthenticatedSession, Depends(get_current_session)],
) -> int:
    return current.user_id
