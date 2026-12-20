import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.dependencies import AuthenticatedSession, get_current_session, get_db_session
from app.schemas.auth import (
    AuthTokensResponse,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
)
from app.schemas.errors import ErrorResponse
from app.services.auth import (
    EmailAlreadyExists,
    InvalidCredentials,
    InvalidRefreshToken,
    login_account,
    logout_session,
    refresh_session,
    register_account,
)
from config import ApiSettings

router = APIRouter(prefix="/auth", tags=["Auth"])
logger = logging.getLogger(__name__)


@router.post(
    "/register",
    status_code=201,
    response_model=AuthTokensResponse,
    responses={
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
def register(
    request: RegisterRequest,
    response: Response,
    session: Annotated[Session, Depends(get_db_session)],
) -> AuthTokensResponse | JSONResponse:
    signing_key = _get_signing_key()
    if signing_key is None:
        return _auth_unavailable("Регистрация временно недоступна")

    try:
        tokens = register_account(session, request, signing_key)
    except EmailAlreadyExists:
        body = ErrorResponse(
            code="email_already_exists", message="Аккаунт с такой почтой уже существует"
        )
        return JSONResponse(status_code=409, content=body.model_dump())
    response.headers["Cache-Control"] = "no-store"
    return tokens


@router.post(
    "/login",
    response_model=AuthTokensResponse,
    responses={
        401: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
def login(
    request: LoginRequest,
    response: Response,
    session: Annotated[Session, Depends(get_db_session)],
) -> AuthTokensResponse | JSONResponse:
    signing_key = _get_signing_key()
    if signing_key is None:
        return _auth_unavailable("Вход временно недоступен")

    try:
        tokens = login_account(session, request, signing_key)
    except InvalidCredentials:
        body = ErrorResponse(
            code="invalid_credentials", message="Неверная электронная почта или пароль"
        )
        return JSONResponse(status_code=401, content=body.model_dump())
    response.headers["Cache-Control"] = "no-store"
    return tokens


@router.post(
    "/refresh",
    response_model=AuthTokensResponse,
    responses={
        401: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
def refresh(
    request: RefreshRequest,
    response: Response,
    session: Annotated[Session, Depends(get_db_session)],
) -> AuthTokensResponse | JSONResponse:
    signing_key = _get_signing_key()
    if signing_key is None:
        return _auth_unavailable("Обновление сессии временно недоступно")

    try:
        tokens = refresh_session(session, request, signing_key)
    except InvalidRefreshToken:
        body = ErrorResponse(
            code="invalid_refresh_token",
            message="Сессия истекла или завершена. Войдите снова.",
        )
        return JSONResponse(status_code=401, content=body.model_dump())

    response.headers["Cache-Control"] = "no-store"
    return tokens


@router.post(
    "/logout",
    status_code=204,
    responses={
        401: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
def logout(
    request: RefreshRequest,
    current: Annotated[AuthenticatedSession, Depends(get_current_session)],
    session: Annotated[Session, Depends(get_db_session)],
) -> Response:
    logout_session(session, current.user_id, current.session_id, request)
    return Response(status_code=204)


def _get_signing_key() -> bytes | None:
    secret = ApiSettings().jwt_secret
    signing_key = secret.get_secret_value().encode() if secret is not None else b""
    if len(signing_key) < 32:
        logger.error("JWT_SECRET must be configured with at least 32 bytes")
        return None
    return signing_key


def _auth_unavailable(message: str) -> JSONResponse:
    body = ErrorResponse(code="auth_unavailable", message=message)
    return JSONResponse(status_code=500, content=body.model_dump())
