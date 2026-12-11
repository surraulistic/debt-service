from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from db.connector import engine
from db.models import Debt, Notification, User, UserSettings
from db.seed import seed_demo_data


@pytest.fixture()
def db_session() -> Session:
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


def test_expected_tables_exist() -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {
        "users",
        "user_settings",
        "debts",
        "repayments",
        "notifications",
        "scheduled_reminders",
        "refresh_tokens",
        "password_reset_tokens",
    }.issubset(tables)


def test_user_email_unique_case_insensitive(db_session: Session) -> None:
    u1 = User(
        name="Тест Один",
        email="CaseCheck@Example.com",
        password_hash="argon2-placeholder",
    )
    db_session.add(u1)
    db_session.flush()

    u2 = User(
        name="Тест Два",
        email="casecheck@example.com",
        password_hash="argon2-placeholder",
    )
    db_session.add(u2)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_debt_status_consistency_constraint(db_session: Session) -> None:
    user = User(
        name="Владелец",
        email="debt-check@example.com",
        password_hash="argon2-placeholder",
    )
    db_session.add(user)
    db_session.flush()

    invalid_closed = Debt(
        user_id=user.id,
        direction="i_owe",
        counterparty_name="Контрагент",
        initial_amount=Decimal("1000.00"),
        remaining_amount=Decimal("500.00"),
        status="closed",
        closed_at=datetime.now(UTC),
    )
    db_session.add(invalid_closed)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_notifications_composite_fk_enforces_debt_owner(db_session: Session) -> None:
    owner = User(
        name="Владелец долга",
        email="owner-fk@example.com",
        password_hash="argon2-placeholder",
    )
    stranger = User(
        name="Чужой пользователь",
        email="stranger-fk@example.com",
        password_hash="argon2-placeholder",
    )
    db_session.add_all([owner, stranger])
    db_session.flush()

    debt = Debt(
        user_id=owner.id,
        direction="i_owe",
        counterparty_name="Сергей",
        initial_amount=Decimal("500.00"),
        remaining_amount=Decimal("500.00"),
        status="active",
    )
    db_session.add(debt)
    db_session.flush()

    bad_notification = Notification(
        user_id=stranger.id,
        debt_id=debt.id,
        event_type="overdue",
        title="Чужое уведомление",
        body="База должна отклонить вставку по составному FK",
        is_read=False,
        dedup_key="cross-user-test",
    )
    db_session.add(bad_notification)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_seed_demo_data_is_idempotent(db_session: Session) -> None:
    first = seed_demo_data(db_session, reference_date=date(2026, 12, 11))
    assert first.created_users >= 0

    alex = db_session.scalar(
        select(User).where(func.lower(User.email) == "alex@example.com")
    )
    maria = db_session.scalar(
        select(User).where(func.lower(User.email) == "maria@example.com")
    )
    assert alex is not None
    assert maria is not None

    alex_settings = db_session.get(UserSettings, alex.id)
    assert alex_settings is not None

    alex_debts = db_session.scalars(select(Debt).where(Debt.user_id == alex.id)).all()
    assert len(alex_debts) == 6

    second = seed_demo_data(db_session, reference_date=date(2026, 12, 11))
    assert second.created_users == 0
    assert second.created_debts == 0
