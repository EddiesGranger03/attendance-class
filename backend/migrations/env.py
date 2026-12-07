"""Alembic env: dùng cùng DATABASE_URL và metadata với ứng dụng."""
import os
import sys
from alembic import context
from sqlalchemy import create_engine

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app.models  # noqa: F401,E402  (đăng ký bảng vào Base.metadata)
from app.core.config import settings  # noqa: E402
from app.core.database import Base, _normalize_postgres_url  # noqa: E402

target_metadata = Base.metadata


def _url() -> str:
    url = os.environ.get("DATABASE_URL") or settings.DATABASE_URL
    return _normalize_postgres_url(url)


def run_migrations_online() -> None:
    engine = create_engine(_url())
    with engine.connect() as conn:
        context.configure(connection=conn, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
