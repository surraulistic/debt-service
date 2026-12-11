import logging
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.dependencies import get_db_session
from app.schemas.auth import AuthTokensResponse, RegisterRequest
from app.schemas.errors import ErrorResponse
from app.services.auth import EmailAlreadyExists, register_account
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
    request: RegisterRequest, session: Annotated[Session, Depends(get_db_session)]
) -> AuthTokensResponse | JSONResponse:
    secret = ApiSettings().jwt_secret
    signing_key = secret.get_secret_value().encode() if secret is not None else b""
    if len(signing_key) < 32:
        logger.error("JWT_SECRET must be configured with at least 32 bytes")
        body = ErrorResponse(
            code="auth_unavailable", message="Регистрация временно недоступна"
        )
        return JSONResponse(status_code=500, content=body.model_dump())

    try:
        return register_account(session, request, signing_key)
    except EmailAlreadyExists:
        body = ErrorResponse(
            code="email_already_exists", message="Аккаунт с такой почтой уже существует"
        )
        return JSONResponse(status_code=409, content=body.model_dump())
