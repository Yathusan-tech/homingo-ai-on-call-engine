
"""SQLite database engine and session management via SQLAlchemy."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    """Declarative base class for all backend ORM models."""


def create_sqlite_engine(database_url: str) -> Engine:
    """Creates a SQLAlchemy engine configured for local SQLite usage with FK enforcement."""
    if database_url.startswith("sqlite:///") and ":memory:" not in database_url:
        db_file_str = database_url.replace("sqlite:///", "", 1)
        Path(db_file_str).parent.mkdir(parents=True, exist_ok=True)

    connect_args = (
        {"check_same_thread": False}
        if database_url.startswith("sqlite")
        else {}
    )

    engine = create_engine(
        database_url,
        connect_args=connect_args,
        future=True,
    )

    if database_url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _enable_sqlite_foreign_keys(
            dbapi_connection,
            _connection_record,
        ) -> None:
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA busy_timeout=5000")
            finally:
                cursor.close()

    return engine


class DatabaseManager:
    """Manages the SQLAlchemy engine and session factory for the FastAPI app."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self.engine = create_sqlite_engine(database_url)

        self.session_factory = sessionmaker(
            bind=self.engine,
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
        )

    def create_tables(self) -> None:
        """Creates tables and safely initializes active incident deduplication."""
        from .models import IncidentORM

        Base.metadata.create_all(bind=self.engine)

        if self.engine.dialect.name != "sqlite":
            raise RuntimeError(
                "Active incident deduplication index currently requires SQLite."
            )

        with self.engine.connect() as connection:
            duplicate_conditions = connection.execute(
                text("""
                    SELECT condition_key, COUNT(*) AS active_count
                    FROM incidents
                    WHERE condition_key IS NOT NULL
                      AND status IN ('detected', 'investigating')
                    GROUP BY condition_key
                    HAVING COUNT(*) > 1
                """)
            ).all()

        if duplicate_conditions:
            details = ", ".join(
                f"{key!r} ({count} active incidents)"
                for key, count in duplicate_conditions
            )

            raise RuntimeError(
                "Cannot initialize active incident deduplication: "
                f"duplicate condition keys already exist: {details}. "
                "Resolve these records manually before restarting."
            )

        deduplication_index = next(
            (
                index
                for index in IncidentORM.__table__.indexes
                if index.name == "uq_incidents_active_condition_key"
            ),
            None,
        )

        if deduplication_index is None:
            raise RuntimeError(
                "Active incident deduplication index is missing from ORM metadata."
            )

        deduplication_index.create(
            bind=self.engine,
            checkfirst=True,
        )

    def get_session(self) -> Generator[Session, None, None]:
        """Yields a database session and always closes it after use."""
        session = self.session_factory()

        try:
            yield session
        finally:
            session.close()
