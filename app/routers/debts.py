from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.orm import Session

from app.dependencies import get_current_user_id, get_db_session
from app.schemas.debts import (
    DebtCreate,
    DebtHistoryResponse,
    DebtListQuery,
    DebtListResponse,
    DebtPatch,
    DebtResponse,
    DebtSummaryResponse,
    Direction,
    RepaymentCreate,
    RepaymentResultResponse,
)
from app.schemas.errors import ErrorResponse
from app.services.debts import (
    create_debt,
    delete_debt,
    get_debt,
    get_debt_history,
    get_debt_summary,
    get_debts,
    record_repayment,
    update_debt,
)

router = APIRouter(prefix="/debts", tags=["Debts"])


@router.post(
    "",
    summary="Создание долга",
    description="Срок можно не указывать или назначить начиная с сегодняшнего дня в часовом поясе владельца.",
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


@router.get(
    "/summary",
    summary="Сводка по выбранному направлению",
    responses={
        401: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
def get_summary(
    direction: Direction,
    user_id: Annotated[int, Depends(get_current_user_id)],
    session: Annotated[Session, Depends(get_db_session)],
) -> DebtSummaryResponse:
    return get_debt_summary(session, user_id, direction)


@router.get(
    "/{debt_id}",
    summary="Карточка долга",
    responses={
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
def get_detail(
    debt_id: Annotated[int, Path(ge=1, le=2**63 - 1)],
    user_id: Annotated[int, Depends(get_current_user_id)],
    session: Annotated[Session, Depends(get_db_session)],
) -> DebtResponse:
    return get_debt(session, user_id, debt_id)


@router.patch(
    "/{debt_id}",
    summary="Редактирование долга",
    description="Срок не может быть раньше дня открытия долга в часовом поясе владельца. Передайте null, чтобы снять срок.",
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
def update(
    debt_id: Annotated[int, Path(ge=1, le=2**63 - 1)],
    request: DebtPatch,
    user_id: Annotated[int, Depends(get_current_user_id)],
    session: Annotated[Session, Depends(get_db_session)],
) -> DebtResponse:
    return update_debt(session, user_id, debt_id, request)


@router.delete(
    "/{debt_id}",
    summary="Удаление долга",
    status_code=204,
    response_class=Response,
    responses={
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
def delete(
    debt_id: Annotated[int, Path(ge=1, le=2**63 - 1)],
    user_id: Annotated[int, Depends(get_current_user_id)],
    session: Annotated[Session, Depends(get_db_session)],
) -> None:
    delete_debt(session, user_id, debt_id)


@router.post(
    "/{debt_id}/repayments",
    summary="Запись частичного или полного возврата",
    description=(
        "В режиме partial сумма должна быть положительной и меньше остатка. "
        "В режиме full сервер возвращает весь остаток. "
        "Каждый возврат добавляет событие repayment_recorded в ленту."
    ),
    status_code=201,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
def repay(
    debt_id: Annotated[int, Path(ge=1, le=2**63 - 1)],
    request: RepaymentCreate,
    user_id: Annotated[int, Depends(get_current_user_id)],
    session: Annotated[Session, Depends(get_db_session)],
) -> RepaymentResultResponse:
    return record_repayment(session, user_id, debt_id, request)


@router.get(
    "/{debt_id}/history",
    summary="История событий и возвратов по долгу",
    responses={
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
def get_history(
    debt_id: Annotated[int, Path(ge=1, le=2**63 - 1)],
    user_id: Annotated[int, Depends(get_current_user_id)],
    session: Annotated[Session, Depends(get_db_session)],
) -> DebtHistoryResponse:
    return get_debt_history(session, user_id, debt_id)
