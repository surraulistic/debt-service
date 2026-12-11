from collections.abc import Iterator

from sqlalchemy.orm import Session


def get_db_session() -> Iterator[Session]:
    from db.connector import get_session

    yield from get_session()
