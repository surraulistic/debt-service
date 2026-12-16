"""initial schema

Revision ID: 32bbdfe9826c
Revises: 
Create Date: 2026-12-11 15:59:42.925002
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '32bbdfe9826c'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('users',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=True), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('email', sa.String(length=255), nullable=False),
    sa.Column('password_hash', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('char_length(trim(email)) > 0', name='chk_users_email_nonempty'),
    sa.CheckConstraint('char_length(trim(name)) > 0', name='chk_users_name_nonempty'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('uq_users_email_lower', 'users', [sa.literal_column('LOWER(email)')], unique=True)
    op.create_table('debts',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=True), nullable=False),
    sa.Column('user_id', sa.BigInteger(), nullable=False),
    sa.Column('direction', sa.String(length=16), nullable=False),
    sa.Column('counterparty_name', sa.String(length=120), nullable=False),
    sa.Column('initial_amount', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('remaining_amount', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('due_date', sa.Date(), nullable=True),
    sa.Column('comment', sa.Text(), nullable=True),
    sa.Column('remind_enabled', sa.Boolean(), nullable=True),
    sa.Column('remind_days_before', postgresql.ARRAY(sa.SmallInteger()), nullable=True),
    sa.Column('remind_time', sa.Time(), nullable=True),
    sa.Column('status', sa.String(length=16), server_default=sa.text("'active'"), nullable=False),
    sa.Column('closed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(status = 'closed' AND remaining_amount = 0 AND closed_at IS NOT NULL) OR (status = 'active' AND remaining_amount > 0 AND closed_at IS NULL)", name='chk_debts_status_consistency'),
    sa.CheckConstraint("direction IN ('i_owe', 'owed_to_me')", name='chk_debts_direction'),
    sa.CheckConstraint("status IN ('active', 'closed')", name='chk_debts_status'),
    sa.CheckConstraint('char_length(trim(counterparty_name)) > 0', name='chk_debts_counterparty_nonempty'),
    sa.CheckConstraint('initial_amount > 0', name='chk_debts_initial_amount_pos'),
    sa.CheckConstraint('remaining_amount >= 0 AND remaining_amount <= initial_amount', name='chk_debts_remaining_bounds'),
    sa.CheckConstraint('remind_days_before IS NULL OR remind_days_before <@ ARRAY[0, 1, 2, 3, 7, 14, 30]::SMALLINT[]', name='chk_debts_remind_days_valid'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'user_id', name='uq_debts_id_user')
    )
    op.create_index('idx_debts_user_dir_status', 'debts', ['user_id', 'direction', 'status'], unique=False)
    op.create_index('idx_debts_user_due_active', 'debts', ['user_id', 'due_date'], unique=False, postgresql_where=sa.text("status = 'active' AND due_date IS NOT NULL"))
    op.create_table('password_reset_tokens',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=True), nullable=False),
    sa.Column('user_id', sa.BigInteger(), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_hash')
    )
    op.create_index('idx_pwd_reset_user_recent', 'password_reset_tokens', ['user_id', sa.literal_column('created_at DESC')], unique=False)
    op.create_table('refresh_tokens',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=True), nullable=False),
    sa.Column('user_id', sa.BigInteger(), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_hash')
    )
    op.create_index('idx_refresh_tokens_user', 'refresh_tokens', ['user_id'], unique=False, postgresql_where=sa.text('revoked_at IS NULL'))
    op.create_table('user_settings',
    sa.Column('user_id', sa.BigInteger(), nullable=False),
    sa.Column('theme', sa.String(length=16), server_default=sa.text("'system'"), nullable=False),
    sa.Column('due_reminders_enabled', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('remind_days_before', postgresql.ARRAY(sa.SmallInteger()), server_default=sa.text("'{1, 0}'"), nullable=False),
    sa.Column('remind_time', sa.Time(), server_default=sa.text("'09:00'"), nullable=False),
    sa.Column('push_enabled', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('email_enabled', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('quiet_hours_enabled', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('quiet_hours_start', sa.Time(), server_default=sa.text("'22:00'"), nullable=False),
    sa.Column('quiet_hours_end', sa.Time(), server_default=sa.text("'09:00'"), nullable=False),
    sa.Column('timezone', sa.String(length=64), server_default=sa.text("'Europe/Moscow'"), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("theme IN ('light', 'dark', 'system')", name='chk_user_settings_theme'),
    sa.CheckConstraint('remind_days_before <@ ARRAY[0, 1, 2, 3, 7, 14, 30]::SMALLINT[]', name='chk_user_settings_remind_days_valid'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id')
    )
    op.create_table('notifications',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=True), nullable=False),
    sa.Column('user_id', sa.BigInteger(), nullable=False),
    sa.Column('debt_id', sa.BigInteger(), nullable=False),
    sa.Column('event_type', sa.String(length=32), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('is_read', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('dedup_key', sa.String(length=255), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("event_type IN ('reminder_before', 'reminder_due', 'overdue', 'repayment_recorded')", name='chk_notifications_event_type'),
    sa.CheckConstraint('(is_read = FALSE AND read_at IS NULL) OR (is_read = TRUE AND read_at IS NOT NULL)', name='chk_notifications_read_consistency'),
    sa.ForeignKeyConstraint(['debt_id', 'user_id'], ['debts.id', 'debts.user_id'], name='fk_notifications_debt_owner', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_notifications_debt', 'notifications', ['debt_id', sa.literal_column('created_at ASC')], unique=False)
    op.create_index('idx_notifications_feed', 'notifications', ['user_id', 'is_read', sa.literal_column('created_at DESC')], unique=False)
    op.create_index('uq_notifications_user_dedup', 'notifications', ['user_id', 'dedup_key'], unique=True)
    op.create_table('repayments',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=True), nullable=False),
    sa.Column('debt_id', sa.BigInteger(), nullable=False),
    sa.Column('amount', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('repayment_date', sa.Date(), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('amount > 0', name='chk_repayments_amount_pos'),
    sa.ForeignKeyConstraint(['debt_id'], ['debts.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_repayments_debt_date', 'repayments', ['debt_id', sa.literal_column('repayment_date DESC'), sa.literal_column('created_at DESC')], unique=False)
    op.create_table('scheduled_reminders',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=True), nullable=False),
    sa.Column('debt_id', sa.BigInteger(), nullable=False),
    sa.Column('trigger_type', sa.String(length=32), nullable=False),
    sa.Column('target_due_date', sa.Date(), nullable=False),
    sa.Column('remind_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('status', sa.String(length=16), server_default=sa.text("'pending'"), nullable=False),
    sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('pending', 'sent', 'cancelled')", name='chk_sched_status'),
    sa.CheckConstraint("trigger_type IN ('before_due', 'on_due', 'overdue_first_day')", name='chk_sched_trigger_type'),
    sa.ForeignKeyConstraint(['debt_id'], ['debts.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_sched_due_pending', 'scheduled_reminders', ['remind_at'], unique=False, postgresql_where=sa.text("status = 'pending'"))
    op.create_index('uq_sched_active_trigger', 'scheduled_reminders', ['debt_id', 'trigger_type', 'target_due_date'], unique=True, postgresql_where=sa.text("status IN ('pending', 'sent')"))


def downgrade() -> None:
    op.drop_index('uq_sched_active_trigger', table_name='scheduled_reminders', postgresql_where=sa.text("status IN ('pending', 'sent')"))
    op.drop_index('idx_sched_due_pending', table_name='scheduled_reminders', postgresql_where=sa.text("status = 'pending'"))
    op.drop_table('scheduled_reminders')
    op.drop_index('idx_repayments_debt_date', table_name='repayments')
    op.drop_table('repayments')
    op.drop_index('uq_notifications_user_dedup', table_name='notifications')
    op.drop_index('idx_notifications_feed', table_name='notifications')
    op.drop_index('idx_notifications_debt', table_name='notifications')
    op.drop_table('notifications')
    op.drop_table('user_settings')
    op.drop_index('idx_refresh_tokens_user', table_name='refresh_tokens', postgresql_where=sa.text('revoked_at IS NULL'))
    op.drop_table('refresh_tokens')
    op.drop_index('idx_pwd_reset_user_recent', table_name='password_reset_tokens')
    op.drop_table('password_reset_tokens')
    op.drop_index('idx_debts_user_due_active', table_name='debts', postgresql_where=sa.text("status = 'active' AND due_date IS NOT NULL"))
    op.drop_index('idx_debts_user_dir_status', table_name='debts')
    op.drop_table('debts')
    op.drop_index('uq_users_email_lower', table_name='users')
    op.drop_table('users')
