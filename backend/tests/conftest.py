import os
import sys
import tempfile

# Force an isolated SQLite DB BEFORE importing app modules, so the real .env DB is never touched.
_TMP_DIR = tempfile.mkdtemp(prefix="attendance_test_")
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_TMP_DIR, "import_time.db").replace(os.sep, "/")
os.environ["USE_SQLITE_FALLBACK"] = "true"

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BACKEND)
sys.path.insert(0, TESTS_DIR)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.core.database import Base, get_db


@pytest.fixture()
def db_session_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    yield factory
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture()
def client(db_session_factory):
    def override_get_db():
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def register_and_login(client, email="teacher@example.com", password="secret123", name="Teacher A"):
    r = client.post("/api/auth/register", json={"email": email, "full_name": name, "password": password})
    assert r.status_code == 201, r.text
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture()
def auth(client):
    return register_and_login(client)


@pytest.fixture()
def classroom(client, auth):
    r = client.post("/api/classes", json={"name": "Lop Toan 9"}, headers=auth)
    assert r.status_code == 201, r.text
    return r.json()


def add_student(client, auth, class_id, name, price):
    r = client.post(f"/api/classes/{class_id}/students",
                    json={"name": name, "price_per_session": price}, headers=auth)
    assert r.status_code == 201, r.text
    return r.json()
