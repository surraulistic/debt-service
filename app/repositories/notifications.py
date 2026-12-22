from sqlalchemy import BigInteger, Select, any_, func, literal, select, update
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session

from app.schemas.notifications import MarkNotificationsReadBody, NotificationsListQuery
from db.models import Notification


def _unread_count_statement(user_id: int) -> Select[tuple[int]]:
    return (
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == user_id, Notification.is_read.is_(False))
    )


def count_unread_notifications(session: Session, user_id: int) -> int:
    return session.execute(_unread_count_statement(user_id)).scalar_one()


def list_notifications(
    session: Session, user_id: int, query: NotificationsListQuery
) -> tuple[int, list[Notification]]:
    filters = [Notification.user_id == user_id]
    if query.unread_only:
        filters.append(Notification.is_read.is_(False))

    statement = (
        select(Notification, _unread_count_statement(user_id).scalar_subquery())
        .where(*filters)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(query.limit)
        .offset(query.offset)
    )
    rows = session.execute(statement).all()
    if rows:
        return rows[0][1], [notification for notification, _ in rows]

    return count_unread_notifications(session, user_id), []


def mark_notifications_read(
    session: Session, user_id: int, request: MarkNotificationsReadBody
) -> int:
    filters = [Notification.user_id == user_id, Notification.is_read.is_(False)]
    if not request.mark_all:
        if not request.notification_ids:
            return 0
        ids = literal(request.notification_ids, type_=ARRAY(BigInteger))
        filters.append(Notification.id == any_(ids))

    statement = (
        update(Notification)
        .where(*filters)
        .values(is_read=True, read_at=func.now())
        .execution_options(synchronize_session=False)
    )
    return session.execute(statement).rowcount
