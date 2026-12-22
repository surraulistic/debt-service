from sqlalchemy.orm import Session

from app.repositories.notifications import (
    count_unread_notifications,
    list_notifications,
    mark_notifications_read,
)
from app.schemas.notifications import (
    MarkNotificationsReadBody,
    MarkNotificationsReadResponse,
    NotificationItem,
    NotificationsListQuery,
    NotificationsListResponse,
)


def get_notifications(
    session: Session, user_id: int, query: NotificationsListQuery
) -> NotificationsListResponse:
    unread_count, notifications = list_notifications(session, user_id, query)
    return NotificationsListResponse(
        unread_count=unread_count,
        items=[
            NotificationItem.model_validate(notification) for notification in notifications
        ],
    )


def read_notifications(
    session: Session, user_id: int, request: MarkNotificationsReadBody
) -> MarkNotificationsReadResponse:
    with session.begin():
        updated_count = mark_notifications_read(session, user_id, request)
        return MarkNotificationsReadResponse(
            updated_count=updated_count,
            unread_count=count_unread_notifications(session, user_id),
        )
