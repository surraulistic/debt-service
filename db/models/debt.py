from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.models.base import Base

if TYPE_CHECKING:
    from db.models.notification import Notification, ScheduledReminder
    from db.models.user import User


class Debt(Base):
    __tablename__ = "debts"
    __table_args__ = (
        CheckConstraint("direction IN ('i_owe', 'owed_to_me')", name="chk_debts_direction"),
        CheckConstraint(
            "char_length(trim(counterparty_name)) > 0",
            name="chk_debts_counterparty_nonempty",
        ),
        CheckConstraint("initial_amount > 0", name="chk_debts_initial_amount_pos"),
        CheckConstraint(
            "remaining_amount >= 0 AND remaining_amount <= initial_amount",
            name="chk_debts_remaining_bounds",
        ),
        CheckConstraint("status IN ('active', 'closed')", name="chk_debts_status"),
        CheckConstraint(
            "(status = 'closed' AND remaining_amount = 0 AND closed_at IS NOT NULL) "
            "OR (status = 'active' AND remaining_amount > 0 AND closed_at IS NULL)",
            name="chk_debts_status_consistency",
        ),
        CheckConstraint(
            "remind_days_before IS NULL "
            "OR remind_days_before <@ ARRAY[0, 1, 2, 3, 7, 14, 30]::SMALLINT[]",
            name="chk_debts_remind_days_valid",
        ),
        UniqueConstraint("id", "user_id", name="uq_debts_id_user"),
        Index("idx_debts_user_dir_status", "user_id", "direction", "status"),
        Index(
            "idx_debts_user_due_active",
            "user_id",
            "due_date",
            postgresql_where=text("status = 'active' AND due_date IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    counterparty_name: Mapped[str] = mapped_column(String(120), nullable=False)
    initial_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    remaining_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    remind_enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    remind_days_before: Mapped[list[int] | None] = mapped_column(
        ARRAY(SmallInteger), nullable=True
    )
    remind_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'active'")
    )
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    user: Mapped[User] = relationship(back_populates="debts")
    repayments: Mapped[list[Repayment]] = relationship(
        back_populates="debt", cascade="all, delete-orphan"
    )
    notifications: Mapped[list[Notification]] = relationship(
        back_populates="debt",
        cascade="all, delete-orphan",
        overlaps="notifications,user",
    )
    scheduled_reminders: Mapped[list[ScheduledReminder]] = relationship(
        back_populates="debt", cascade="all, delete-orphan"
    )


class Repayment(Base):
    __tablename__ = "repayments"
    __table_args__ = (
        CheckConstraint("amount > 0", name="chk_repayments_amount_pos"),
        Index(
            "idx_repayments_debt_date",
            "debt_id",
            text("repayment_date DESC"),
            text("created_at DESC"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    debt_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("debts.id", ondelete="CASCADE"), nullable=False
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    repayment_date: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    debt: Mapped[Debt] = relationship(back_populates="repayments")
