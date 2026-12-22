from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from uuid import uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from psycopg.errors import UniqueViolation
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import Unauthorized
from app.repositories.auth import (
    create_account,
    create_refresh_token,
    find_refresh_token_user_id,
    is_active_refresh_session,
    lock_account_by_email,
    lock_account_by_id,
    revoke_active_refresh_token,
    revoke_all_sessions,
)
from app.schemas.auth import (
    AuthTokensResponse,
    LoginRequest,
    PasswordChangeBody,
    RefreshRequest,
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


class InvalidRefreshToken(Exception):
    pass


class InvalidCurrentPassword(Exception):
    pass


class PasswordUnchanged(Exception):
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
        user = lock_account_by_email(session, request.email)
        password_hash = user.password_hash if user is not None else DUMMY_PASSWORD_HASH
        try:
            password_hasher.verify(password_hash, request.password.get_secret_value())
        except (InvalidHashError, VerificationError):
            raise InvalidCredentials from None

        if user is None:
            raise InvalidCredentials

        return _issue_tokens(session, user, signing_key)


def refresh_session(
    session: Session, request: RefreshRequest, signing_key: bytes
) -> AuthTokensResponse:
    token_hash = _hash_refresh_token(request.refresh_token.get_secret_value())
    with session.begin():
        user_id = find_refresh_token_user_id(session, token_hash)
        if user_id is None:
            raise InvalidRefreshToken

        # Account updates and session issuance serialize on the same row.
        # Always acquire the account lock before updating refresh tokens.
        user = lock_account_by_id(session, user_id)
        if user is None:
            raise InvalidRefreshToken

        if revoke_active_refresh_token(session, token_hash, user_id=user_id) is None:
            raise InvalidRefreshToken

        return _issue_tokens(session, user, signing_key)


def _hash_refresh_token(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def get_user_profile(session: Session, user_id: int) -> UserPublic:
    user = session.get(User, user_id)
    if user is None:
        raise Unauthorized
    return _public_user(user)


def _public_user(user: User) -> UserPublic:
    return UserPublic(
        id=user.id,
        name=user.name,
        email=user.email,
        created_at=user.created_at.astimezone(UTC),
    )


def logout_session(
    session: Session, user_id: int, session_id: int, request: RefreshRequest
) -> None:
    token_hash = _hash_refresh_token(request.refresh_token.get_secret_value())
    with session.begin():
        if lock_account_by_id(session, user_id) is None:
            raise Unauthorized
        revoked_user = revoke_active_refresh_token(
            session, token_hash, user_id=user_id, session_id=session_id
        )
        if revoked_user is None:
            raise Unauthorized


def change_password(
    session: Session, user_id: int, session_id: int, request: PasswordChangeBody
) -> None:
    with session.begin():
        user = lock_account_by_id(session, user_id)
        if user is None or not is_active_refresh_session(session, user_id, session_id):
            raise Unauthorized

        try:
            password_hasher.verify(
                user.password_hash, request.current_password.get_secret_value()
            )
        except (InvalidHashError, VerificationError):
            raise InvalidCurrentPassword from None

        if request.new_password == request.current_password:
            raise PasswordUnchanged

        user.password_hash = password_hasher.hash(request.new_password.get_secret_value())
        user.updated_at = func.clock_timestamp()
        revoke_all_sessions(session, user_id)


def _issue_tokens(
    session: Session, user: User, signing_key: bytes
) -> AuthTokensResponse:
    now = datetime.now(UTC)
    refresh_token = token_urlsafe(32)
    session_id = create_refresh_token(
        session,
        user_id=user.id,
        token_hash=_hash_refresh_token(refresh_token),
        expires_at=now + REFRESH_TOKEN_LIFETIME,
    )
    access_token = jwt.encode(
        {
            "sub": str(user.id),
            "iat": now,
            "exp": now + ACCESS_TOKEN_LIFETIME,
            "jti": uuid4().hex,
            "sid": str(session_id),
        },
        signing_key,
        algorithm="HS256",
    )
    return AuthTokensResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=_public_user(user),
    )
