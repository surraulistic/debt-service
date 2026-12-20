from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe

import jwt
from argon2 import PasswordHasher
from psycopg.errors import UniqueViolation
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.repositories.auth import create_account
from app.schemas.auth import AuthTokensResponse, RegisterRequest, UserPublic

ACCESS_TOKEN_LIFETIME = timedelta(minutes=15)
REFRESH_TOKEN_LIFETIME = timedelta(days=30)
password_hasher = PasswordHasher()


class EmailAlreadyExists(Exception):
    pass


def register_account(
    session: Session, request: RegisterRequest, signing_key: bytes
) -> AuthTokensResponse:
    password_hash = password_hasher.hash(request.password.get_secret_value())
    refresh_token = token_urlsafe(32)
    now = datetime.now(UTC)

    try:
        with session.begin():
            user = create_account(
                session,
                name=request.name,
                email=request.email,
                password_hash=password_hash,
                refresh_token_hash=sha256(refresh_token.encode()).hexdigest(),
                refresh_expires_at=now + REFRESH_TOKEN_LIFETIME,
            )
            access_token = jwt.encode(
                {"sub": str(user.id), "iat": now, "exp": now + ACCESS_TOKEN_LIFETIME},
                signing_key,
                algorithm="HS256",
            )
            response = AuthTokensResponse(
                access_token=access_token,
                refresh_token=refresh_token,
                user=UserPublic(
                    id=user.id,
                    name=user.name,
                    email=user.email,
                    created_at=user.created_at.astimezone(UTC),
                ),
            )
    except IntegrityError as error:
        if (
            isinstance(error.orig, UniqueViolation)
            and error.orig.diag.constraint_name == "uq_users_email_lower"
        ):
            raise EmailAlreadyExists from error
        raise

    return response
