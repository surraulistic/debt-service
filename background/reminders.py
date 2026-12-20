import logging
from datetime import UTC, datetime

from sqlalchemy.exc import SQLAlchemyError

from app.services.reminders import run_reminders
from db.connector import SessionLocal

logger = logging.getLogger(__name__)


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    try:
        with SessionLocal() as session:
            result = run_reminders(session, datetime.now(UTC))
    except SQLAlchemyError as exc:
        # Текст исключения может содержать параметры запроса с данными долга.
        logger.error("Reminder job failed (%s)", type(exc).__name__)
        return 1
    except Exception:
        logger.exception("Reminder job failed")
        return 1
    logger.info("Reminders created=%s errors=%s", result.created, result.errors)
    return int(result.errors > 0)


if __name__ == "__main__":
    raise SystemExit(main())
