"""SQLite persistence via SQLAlchemy. Single local file, no migrations yet
(schema is still expected to change through the next phases) - the dev
database can simply be deleted and recreated via `init_db()`.
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

DB_PATH = os.environ.get("SCOREBOARD_DB_PATH", os.path.join(os.path.dirname(os.path.dirname(__file__)), "scoreboard.db"))

engine = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def init_db() -> None:
    from . import models  # noqa: F401  (registers models on Base.metadata)

    Base.metadata.create_all(engine)
    _add_missing_columns()


def _add_missing_columns() -> None:
    """Keine echten Migrationen: neue Spalten an bestehenden Tabellen werden
    hier nachgetragen (create_all aendert vorhandene Tabellen nicht)."""
    with engine.begin() as conn:
        for table in Base.metadata.tables.values():
            existing = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table.name})")}
            for column in table.columns:
                if column.name in existing or column.server_default is None:
                    continue
                ddl_type = column.type.compile(engine.dialect)
                default = column.server_default.arg
                conn.exec_driver_sql(
                    f"ALTER TABLE {table.name} ADD COLUMN {column.name} {ddl_type} NOT NULL DEFAULT '{default}'"
                )


@contextmanager
def session_scope() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
