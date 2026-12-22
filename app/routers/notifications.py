from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.dependencies import get_current_user_id, get_db_session
from app.schemas.errors import ErrorResponse
from app.schemas.notifications import (
    MarkNotificationsReadBody,
    MarkNotificationsReadResponse,
    NotificationsListQuery,
    NotificationsListResponse,
)
from app.services.notifications import get_notifications, read_notifications

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get(
    "",
    summary="Лента уведомлений",
    responses={401: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def get_list(
    query: Annotated[NotificationsListQuery, Query()],
    user_id: Annotated[int, Depends(get_current_user_id)],
    session: Annotated[Session, Depends(get_db_session)],
) -> NotificationsListResponse:
    return get_notifications(session, user_id, query)


@router.patch(
    "/read",
    summary="Отметка уведомлений о прочтении",
    responses={401: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def mark_read(
    request: MarkNotificationsReadBody,
    user_id: Annotated[int, Depends(get_current_user_id)],
    session: Annotated[Session, Depends(get_db_session)],
) -> MarkNotificationsReadResponse:
    return read_notifications(session, user_id, request)
