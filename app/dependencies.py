from collections.abc import Iterator
from typing import Annotated

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.errors import AuthUnavailable, Unauthorized
from config import ApiSettings

bearer = HTTPBearer(auto_error=False, scheme_name="BearerAuth")


def get_db_session() -> Iterator[Session]:
    from db.connector import get_session

    yield from get_session()


def get_current_user_id(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> int:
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
            options={"require": ["sub", "exp", "iat"]},
        )
        user_id = int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError) as error:
        raise Unauthorized from error

    if not 0 < user_id < 2**63:
        raise Unauthorized
    return user_id
