from datetime import timedelta

from jose import jwt

from app.core.config import settings
from app.core.security import create_access_token, get_password_hash, verify_password
from app.core.database import _normalize_postgres_url


def test_hash_and_verify_password():
    h = get_password_hash("abc123")
    assert h != "abc123"
    assert verify_password("abc123", h)
    assert not verify_password("wrong", h)


def test_verify_password_with_invalid_hash_returns_false():
    assert verify_password("abc", "not-a-bcrypt-hash") is False


def test_create_access_token_contains_subject():
    token = create_access_token("user-1", expires_delta=timedelta(minutes=5))
    payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    assert payload["sub"] == "user-1"
    assert payload["exp"] > payload["iat"]


def test_normalize_postgres_url():
    assert _normalize_postgres_url("postgres://u:p@h/db") == "postgresql+psycopg2://u:p@h/db"
    assert _normalize_postgres_url("postgresql://u:p@h/db") == "postgresql+psycopg2://u:p@h/db"
    assert _normalize_postgres_url("postgresql+psycopg://u:p@h/db") == "postgresql+psycopg2://u:p@h/db"
    assert _normalize_postgres_url("sqlite:///x.db") == "sqlite:///x.db"
