import importlib.util
import json
import os
import sqlite3
from pathlib import Path

import pytest

from app.core.database import can_fallback_to_sqlite

BACKUP_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "backup_db.py"


@pytest.mark.parametrize("url", [
    "postgresql://u:p@localhost:5432/db",
    "postgresql://u:p@127.0.0.1/db",
])
def test_fallback_allowed_for_local_db(url: str) -> None:
    assert can_fallback_to_sqlite(url, True) is True


@pytest.mark.parametrize("url", [
    "postgresql://u:p@dpg-abc.singapore-postgres.render.com/db",
    "postgres://u:p@db.supabase.co:5432/db",
    "postgresql://u:p@db:5432/db",  # docker-compose service name: still not a dev machine
    "not a url",
])
def test_fallback_blocked_for_cloud_db(url: str) -> None:
    assert can_fallback_to_sqlite(url, True) is False


def test_fallback_disabled_by_setting() -> None:
    assert can_fallback_to_sqlite("postgresql://u:p@localhost/db", False) is False


def test_backup_script_dumps_all_tables(tmp_path: Path) -> None:
    db_file = tmp_path / "src.db"
    con = sqlite3.connect(db_file)
    con.execute("CREATE TABLE users (id TEXT PRIMARY KEY, full_name TEXT)")
    con.execute("INSERT INTO users VALUES ('1', 'Cô Lan'), ('2', 'Thầy Minh')")
    con.execute("CREATE TABLE classrooms (id TEXT PRIMARY KEY, name TEXT)")
    con.commit()
    con.close()

    spec = importlib.util.spec_from_file_location("backup_db", BACKUP_SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    out_dir = mod.backup(f"sqlite:///{db_file.as_posix()}", tmp_path / "backups")
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["tables"] == {"users": 2, "classrooms": 0}
    users = json.loads((out_dir / "users.json").read_text(encoding="utf-8"))
    assert {u["full_name"] for u in users} == {"Cô Lan", "Thầy Minh"}


def test_backup_script_normalizes_postgres_url() -> None:
    spec = importlib.util.spec_from_file_location("backup_db", BACKUP_SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.normalize_url("postgres://u:p@h/db") == "postgresql+psycopg2://u:p@h/db"
