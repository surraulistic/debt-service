from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.dependencies import get_current_user_id, get_db_session
from app.schemas.debts import DebtCreate, DebtListQuery, DebtListResponse, DebtResponse
from app.schemas.errors import ErrorResponse
from app.services.debts import create_debt, get_debts

router = APIRouter(prefix="/debts", tags=["Debts"])


@router.post(
    "",
    summary="Создание долга",
    status_code=201,
    responses={
        401: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
def create(
    request: DebtCreate,
    user_id: Annotated[int, Depends(get_current_user_id)],
    session: Annotated[Session, Depends(get_db_session)],
) -> DebtResponse:
    return create_debt(session, user_id, request)


@router.get(
    "",
    summary="Список долгов с поиском, фильтрацией и сортировкой",
    responses={
        401: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
def get_list(
    query: Annotated[DebtListQuery, Query()],
    user_id: Annotated[int, Depends(get_current_user_id)],
    session: Annotated[Session, Depends(get_db_session)],
) -> DebtListResponse:
    return get_debts(session, user_id, query)
