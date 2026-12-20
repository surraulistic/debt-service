from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.models.base import Base

if TYPE_CHECKING:
    from db.models.debt import Debt
    from db.models.user import User


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        ForeignKeyConstraint(
            ["debt_id", "user_id"],
            ["debts.id", "debts.user_id"],
            ondelete="CASCADE",
            name="fk_notifications_debt_owner",
        ),
        CheckConstraint(
            "event_type IN ('reminder_before', 'reminder_due', 'overdue', 'repayment_recorded')",
            name="chk_notifications_event_type",
        ),
        CheckConstraint(
            "(is_read = FALSE AND read_at IS NULL) OR (is_read = TRUE AND read_at IS NOT NULL)",
            name="chk_notifications_read_consistency",
        ),
        Index("uq_notifications_user_dedup", "user_id", "dedup_key", unique=True),
        Index("idx_notifications_feed", "user_id", "is_read", text("created_at DESC")),
        Index("idx_notifications_debt", "debt_id", text("created_at ASC")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    debt_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    is_read: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    dedup_key: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    user: Mapped[User] = relationship(
        back_populates="notifications", overlaps="debt,notifications"
    )
    debt: Mapped[Debt] = relationship(
        back_populates="notifications", overlaps="notifications,user"
    )


class ScheduledReminder(Base):
    __tablename__ = "scheduled_reminders"
    __table_args__ = (
        CheckConstraint(
            "trigger_type IN ('before_due', 'on_due', 'overdue_first_day')",
            name="chk_sched_trigger_type",
        ),
        CheckConstraint(
            "status IN ('pending', 'sent', 'cancelled')",
            name="chk_sched_status",
        ),
        CheckConstraint(
            "(trigger_type = 'before_due' AND days_before IN (1, 2, 3, 7, 14, 30)) "
            "OR (trigger_type <> 'before_due' AND days_before = 0)",
            name="chk_sched_days_before",
        ),
        Index(
            "uq_sched_active_trigger",
            "debt_id",
            "trigger_type",
            "target_due_date",
            "days_before",
            unique=True,
            postgresql_where=text("status IN ('pending', 'sent')"),
        ),
        Index(
            "idx_sched_due_pending",
            "remind_at",
            postgresql_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    debt_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("debts.id", ondelete="CASCADE"), nullable=False
    )
    trigger_type: Mapped[str] = mapped_column(String(32), nullable=False)
    days_before: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("0")
    )
    target_due_date: Mapped[date] = mapped_column(Date, nullable=False)
    remind_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'pending'")
    )
    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    debt: Mapped[Debt] = relationship(back_populates="scheduled_reminders")
