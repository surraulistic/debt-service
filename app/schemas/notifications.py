from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool

NotificationId = Annotated[int, Field(strict=True, ge=1, le=2**63 - 1)]


class NotificationItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    debt_id: int
    event_type: Literal[
        "reminder_before", "reminder_due", "overdue", "repayment_recorded"
    ]
    title: str
    body: str
    is_read: bool
    read_at: datetime | None = None
    created_at: datetime


class NotificationsListQuery(BaseModel):
    unread_only: bool = False
    limit: int = Field(default=50, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=2**63 - 1)


class NotificationsListResponse(BaseModel):
    unread_count: int
    items: list[NotificationItem]


class MarkNotificationsReadBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mark_all: StrictBool = False
    notification_ids: list[NotificationId] = Field(default_factory=list)


class MarkNotificationsReadResponse(BaseModel):
    updated_count: int
    unread_count: int
