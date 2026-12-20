from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from argon2 import PasswordHasher
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from db.connector import SessionLocal
from db.models import (
    Debt,
    Notification,
    Repayment,
    ScheduledReminder,
    User,
    UserSettings,
)

DEMO_PASSWORD = "Password123"
_password_hasher = PasswordHasher()


@dataclass(frozen=True)
class SeedResult:
    created_users: int
    created_debts: int


def _get_or_create_user(
    session: Session,
    *,
    name: str,
    email: str,
    password_hash: str,
) -> tuple[User, bool]:
    existing = session.scalar(
        select(User).where(func.lower(User.email) == email.lower())
    )
    if existing is not None:
        return existing, False

    user = User(name=name, email=email, password_hash=password_hash)
    session.add(user)
    session.flush()
    session.add(UserSettings(user_id=user.id))
    return user, True


def seed_demo_data(session: Session, *, reference_date: date | None = None) -> SeedResult:
    today = reference_date or date.today()
    reference_time = datetime.combine(today, time(9), tzinfo=UTC)
    password_hash = _password_hasher.hash(DEMO_PASSWORD)

    created_users = 0
    created_debts = 0

    alex, alex_created = _get_or_create_user(
        session,
        name="Алексей",
        email="alex@example.com",
        password_hash=password_hash,
    )
    if alex_created:
        created_users += 1
        alex_debts = [
            Debt(
                user_id=alex.id,
                direction="i_owe",
                counterparty_name="Артур",
                initial_amount=Decimal("3400.00"),
                remaining_amount=Decimal("3400.00"),
                due_date=today - timedelta(days=5),
                created_at=reference_time - timedelta(days=15),
                comment="Взял на поездку",
                remind_enabled=True,
                status="active",
            ),
            Debt(
                user_id=alex.id,
                direction="i_owe",
                counterparty_name="Саид",
                initial_amount=Decimal("200.00"),
                remaining_amount=Decimal("200.00"),
                due_date=today + timedelta(days=2),
                comment="Обед в пятницу",
                remind_enabled=True,
                status="active",
            ),
            Debt(
                user_id=alex.id,
                direction="i_owe",
                counterparty_name="Андрей Сафронов",
                initial_amount=Decimal("900.00"),
                remaining_amount=Decimal("900.00"),
                due_date=None,
                comment="Вернуть на карту за билеты",
                remind_enabled=False,
                status="active",
            ),
            Debt(
                user_id=alex.id,
                direction="owed_to_me",
                counterparty_name="Денис",
                initial_amount=Decimal("8000.00"),
                remaining_amount=Decimal("5500.00"),
                due_date=today + timedelta(days=8),
                created_at=reference_time - timedelta(days=20),
                comment="Поездка в Казань",
                remind_enabled=True,
                status="active",
            ),
            Debt(
                user_id=alex.id,
                direction="owed_to_me",
                counterparty_name="Илья",
                initial_amount=Decimal("1500.00"),
                remaining_amount=Decimal("1500.00"),
                due_date=today + timedelta(days=14),
                comment="За билеты в кино",
                remind_enabled=True,
                status="active",
            ),
            Debt(
                user_id=alex.id,
                direction="owed_to_me",
                counterparty_name="Полина",
                initial_amount=Decimal("1200.00"),
                remaining_amount=Decimal("0.00"),
                due_date=None,
                comment="Общий подарок",
                remind_enabled=False,
                status="closed",
                created_at=reference_time - timedelta(days=21),
                closed_at=reference_time - timedelta(days=11),
            ),
        ]
        session.add_all(alex_debts)
        session.flush()
        created_debts += len(alex_debts)

        artur_debt, said_debt, _, denis_debt, ilya_debt, polina_debt = alex_debts

        session.add_all(
            [
                Repayment(
                    debt_id=denis_debt.id,
                    amount=Decimal("2500.00"),
                    repayment_date=today - timedelta(days=10),
                    created_at=reference_time - timedelta(days=10),
                    note="Перевод на карту",
                ),
                Repayment(
                    debt_id=polina_debt.id,
                    amount=Decimal("1200.00"),
                    repayment_date=today - timedelta(days=11),
                    created_at=polina_debt.closed_at,
                    note="Закрыт полностью",
                ),
            ]
        )

        session.add_all(
            [
                Notification(
                    user_id=alex.id,
                    debt_id=artur_debt.id,
                    event_type="overdue",
                    title="Просрочен долг · Артур",
                    created_at=reference_time - timedelta(days=4),
                    body="Срок возврата 3 400 ₽ уже прошёл.",
                    is_read=False,
                    dedup_key=f"debt:{artur_debt.id}:overdue:{today.isoformat()}",
                ),
                Notification(
                    user_id=alex.id,
                    debt_id=said_debt.id,
                    event_type="reminder_before",
                    title="Скоро возврат · Саид",
                    body="Через 2 дня нужно вернуть 200 ₽.",
                    is_read=False,
                    dedup_key=f"debt:{said_debt.id}:reminder_before:{today.isoformat()}",
                ),
                Notification(
                    user_id=alex.id,
                    debt_id=denis_debt.id,
                    event_type="repayment_recorded",
                    title="Записан возврат · Денис",
                    body="Учтён частичный возврат 2 500 ₽, остаток 5 500 ₽.",
                    is_read=True,
                    created_at=reference_time - timedelta(days=10),
                    read_at=reference_time - timedelta(days=9),
                    dedup_key=f"debt:{denis_debt.id}:repayment:seed-1",
                ),
            ]
        )

        session.add_all(
            [
                ScheduledReminder(
                    debt_id=said_debt.id,
                    trigger_type="on_due",
                    days_before=0,
                    target_due_date=said_debt.due_date,
                    remind_at=datetime.combine(
                        said_debt.due_date, time(9, 0), tzinfo=UTC
                    ),
                    status="pending",
                ),
                ScheduledReminder(
                    debt_id=ilya_debt.id,
                    trigger_type="before_due",
                    days_before=1,
                    target_due_date=ilya_debt.due_date,
                    remind_at=datetime.combine(
                        ilya_debt.due_date - timedelta(days=1), time(9, 0), tzinfo=UTC
                    ),
                    status="pending",
                ),
            ]
        )

    maria, maria_created = _get_or_create_user(
        session,
        name="Мария",
        email="maria@example.com",
        password_hash=password_hash,
    )
    if maria_created:
        created_users += 1
        maria_debts = [
            Debt(
                user_id=maria.id,
                direction="i_owe",
                counterparty_name="Анна",
                initial_amount=Decimal("1800.00"),
                remaining_amount=Decimal("1800.00"),
                due_date=today + timedelta(days=5),
                comment="Мастер-класс",
                remind_enabled=True,
                status="active",
            ),
            Debt(
                user_id=maria.id,
                direction="owed_to_me",
                counterparty_name="Олег",
                initial_amount=Decimal("4200.00"),
                remaining_amount=Decimal("4200.00"),
                due_date=today + timedelta(days=10),
                comment="Аренда камеры",
                remind_enabled=True,
                status="active",
            ),
        ]
        session.add_all(maria_debts)
        created_debts += len(maria_debts)

    session.commit()
    return SeedResult(created_users=created_users, created_debts=created_debts)


def main() -> None:
    with SessionLocal() as session:
        result = seed_demo_data(session)
    print(
        f"Seed complete: created_users={result.created_users}, "
        f"created_debts={result.created_debts}"
    )


if __name__ == "__main__":
    main()
