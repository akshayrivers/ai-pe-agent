from __future__ import annotations

from sqlmodel import Session, SQLModel, create_engine

from app.config import get_settings
from app.paths import DATA_DIR

_engine = None


def reset_engine() -> None:
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = None


def get_engine():
    global _engine
    if _engine is None:
        url = get_settings().database_url
        if url.startswith("sqlite:///./"):
            DATA_DIR.mkdir(parents=True, exist_ok=True)
        connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        _engine = create_engine(url, connect_args=connect_args)
    return _engine


def session_scope() -> Session:
    return Session(get_engine(), expire_on_commit=False)


def init_db() -> None:
    from app import models  # noqa: F401
    from app.sandbox_db import ensure_sandbox_db
    from app.seed import seed_if_empty

    SQLModel.metadata.create_all(get_engine())
    with session_scope() as session:
        seed_if_empty(session)
    ensure_sandbox_db()
