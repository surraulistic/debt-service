from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.dependencies import get_current_user_id, get_db_session
from app.schemas.auth import UserPublic
from app.schemas.errors import ErrorResponse
from app.services.auth import get_user_profile

router = APIRouter(prefix="/me", tags=["Me"])


@router.get(
    "",
    summary="Профиль текущего пользователя",
    responses={401: {"model": ErrorResponse}, 500: {"model": ErrorResponse}},
)
def get_profile(
    user_id: Annotated[int, Depends(get_current_user_id)],
    session: Annotated[Session, Depends(get_db_session)],
) -> UserPublic:
    return get_user_profile(session, user_id)
