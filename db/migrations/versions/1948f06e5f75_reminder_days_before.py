"""distinguish reminders by days before due date

Revision ID: 1948f06e5f75
Revises: 32bbdfe9826c
Create Date: 2026-12-15 17:11:16.000091
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '1948f06e5f75'
down_revision: Union[str, Sequence[str], None] = '32bbdfe9826c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _replace_index(columns: list[str]) -> None:
    op.drop_index("uq_sched_active_trigger", table_name="scheduled_reminders")
    op.create_index(
        "uq_sched_active_trigger",
        "scheduled_reminders",
        columns,
        unique=True,
        postgresql_where=sa.text("status IN ('pending', 'sent')"),
    )


def upgrade() -> None:
    op.add_column(
        "scheduled_reminders",
        sa.Column("days_before", sa.SmallInteger(), nullable=False, server_default=sa.text("0")),
    )
    op.execute("""
        UPDATE scheduled_reminders AS r
        SET days_before = r.target_due_date
            - (r.remind_at AT TIME ZONE COALESCE(s.timezone, 'Europe/Moscow'))::date
        FROM debts AS d
        LEFT JOIN user_settings AS s ON s.user_id = d.user_id
        WHERE r.debt_id = d.id AND r.trigger_type = 'before_due'
    """)
    op.create_check_constraint(
        "chk_sched_days_before",
        "scheduled_reminders",
        "(trigger_type = 'before_due' AND days_before IN (1, 2, 3, 7, 14, 30)) "
        "OR (trigger_type <> 'before_due' AND days_before = 0)",
    )
    _replace_index(["debt_id", "trigger_type", "target_due_date", "days_before"])


def downgrade() -> None:
    # Несовместимые с прежним индексом напоминания нельзя удалять при откате.
    _replace_index(["debt_id", "trigger_type", "target_due_date"])
    op.drop_constraint("chk_sched_days_before", "scheduled_reminders", type_="check")
    op.drop_column("scheduled_reminders", "days_before")
