from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from psycopg.errors import UniqueViolation
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.repositories.auth import (
    create_account,
    create_refresh_token,
    find_account_by_email,
)
from app.schemas.auth import (
    AuthTokensResponse,
    LoginRequest,
    RegisterRequest,
    UserPublic,
)
from db.models import User

ACCESS_TOKEN_LIFETIME = timedelta(minutes=15)
REFRESH_TOKEN_LIFETIME = timedelta(days=30)
password_hasher = PasswordHasher()
# Perform an Argon2 verification for unknown emails as well.
DUMMY_PASSWORD_HASH = password_hasher.hash(token_urlsafe(32))


class EmailAlreadyExists(Exception):
    pass


class InvalidCredentials(Exception):
    pass


def register_account(
    session: Session, request: RegisterRequest, signing_key: bytes
) -> AuthTokensResponse:
    password_hash = password_hasher.hash(request.password.get_secret_value())

    try:
        with session.begin():
            user = create_account(
                session,
                name=request.name,
                email=request.email,
                password_hash=password_hash,
            )
            return _issue_tokens(session, user, signing_key)
    except IntegrityError as error:
        if (
            isinstance(error.orig, UniqueViolation)
            and error.orig.diag.constraint_name == "uq_users_email_lower"
        ):
            raise EmailAlreadyExists from error
        raise


def login_account(
    session: Session, request: LoginRequest, signing_key: bytes
) -> AuthTokensResponse:
    with session.begin():
        user = find_account_by_email(session, request.email)
        password_hash = user.password_hash if user is not None else DUMMY_PASSWORD_HASH
        try:
            password_hasher.verify(password_hash, request.password.get_secret_value())
        except (InvalidHashError, VerificationError):
            raise InvalidCredentials from None

        if user is None:
            raise InvalidCredentials

        return _issue_tokens(session, user, signing_key)


def _issue_tokens(
    session: Session, user: User, signing_key: bytes
) -> AuthTokensResponse:
    now = datetime.now(UTC)
    refresh_token = token_urlsafe(32)
    create_refresh_token(
        session,
        user_id=user.id,
        token_hash=sha256(refresh_token.encode()).hexdigest(),
        expires_at=now + REFRESH_TOKEN_LIFETIME,
    )
    access_token = jwt.encode(
        {"sub": str(user.id), "iat": now, "exp": now + ACCESS_TOKEN_LIFETIME},
        signing_key,
        algorithm="HS256",
    )
    return AuthTokensResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=UserPublic(
            id=user.id,
            name=user.name,
            email=user.email,
            created_at=user.created_at.astimezone(UTC),
        ),
    )
