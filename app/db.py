from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.settings import settings

_engine: Engine | None = None

# Recycle pooled MariaDB/MySQL connections well before MariaDB's default 8h wait_timeout.
POOL_RECYCLE_SECONDS = 1800


def get_engine(url: str = settings.database_url) -> Engine:
    """Builds a database engine.

    An in-memory SQLite URL gets a shared connection, so every session sees the same
    data. Network databases enable `pool_pre_ping` and periodic connection recycling
    so idle sockets closed by MariaDB/MySQL recover automatically.

    Args:
        url: The SQLAlchemy URL of the database.

    Returns:
        The engine for that database.
    """
    if not url.startswith("sqlite"):
        return create_engine(
            url,
            pool_pre_ping=True,
            pool_recycle=POOL_RECYCLE_SECONDS,
        )

    connect_args = {"check_same_thread": False}
    if url == "sqlite://":
        # In-memory SQLite: use StaticPool so all connections share the same DB
        return create_engine(
            url,
            connect_args=connect_args,
            poolclass=StaticPool,
        )
    return create_engine(url, connect_args=connect_args)


def create_db_and_tables(engine: Engine) -> None:
    """Creates every table from the models, without recording a migration version.

    The application schema is managed by Alembic. This helper is for tests that need an
    empty throwaway database.

    Args:
        engine: The engine of the database to fill.
    """
    SQLModel.metadata.create_all(engine)


def set_engine(engine: Engine) -> None:
    """Sets the engine that request sessions use.

    Args:
        engine: The engine to use from now on.
    """
    global _engine
    _engine = engine


def is_engine_set() -> bool:
    """Tells whether an engine has been set.

    Returns:
        `True` when `set_engine` has been called.
    """
    return _engine is not None


def get_session() -> Iterator[Session]:
    """Provides a database session for one request, closed afterwards.

    Yields:
        A session bound to the configured engine.

    Raises:
        RuntimeError: When no engine has been set.
    """
    if _engine is None:
        raise RuntimeError("engine not initialized; call set_engine()")
    with Session(_engine) as session:
        yield session


# Key in `Session.info` that tells the repositories not to commit on their own.
_ATOMIC_KEY = "atomic"


def commit_unless_atomic(session: Session) -> None:
    """Commits a write, unless the session is inside an `atomic` block.

    Repositories call this instead of `session.commit()`. Inside an `atomic` block it
    only flushes, so the write is visible to the next statement but can still be
    rolled back.

    Args:
        session: The session that holds the write.
    """
    if session.info.get(_ATOMIC_KEY):
        session.flush()
    else:
        session.commit()


@contextmanager
def atomic(session: Session) -> Iterator[None]:
    """Makes everything written inside the block succeed or fail together.

    Every repository on this session stops committing for the length of the block. If
    the block raises, all of it is rolled back and the error continues. Blocks do not
    nest: the inner one joins the outer one and leaves the commit to it.

    Args:
        session: The session whose writes are grouped.

    Yields:
        Nothing. Write inside the `with` block.
    """
    if session.info.get(_ATOMIC_KEY):
        yield
        return
    session.info[_ATOMIC_KEY] = True
    committed = False
    try:
        yield
        session.commit()
        committed = True
    finally:
        # Anything that leaves the block without committing rolls back, whatever
        # the cause. There is no `except`, so the error continues untouched.
        if not committed:
            session.rollback()
        session.info.pop(_ATOMIC_KEY, None)
