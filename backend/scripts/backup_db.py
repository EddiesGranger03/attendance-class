"""Read-only backup of every table in the attendance database to JSON files.

Usage (PowerShell):
    $env:BACKUP_DATABASE_URL = "postgresql://user:pass@host:5432/db"   # External URL from Render
    python backend/scripts/backup_db.py
    # or: python backend/scripts/backup_db.py --out D:/backups

Writes ``backups/<UTC timestamp>/<table>.json`` plus ``manifest.json`` (row counts).
Runs inside a READ ONLY transaction on PostgreSQL and never imports ``app`` (which would
run create_all / ALTER TABLE on the target database).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import MetaData, create_engine, text

DEFAULT_OUT = Path(__file__).resolve().parents[2] / "backups"


def normalize_url(url: str) -> str:
    """Force the psycopg2 driver for PostgreSQL URLs (same rule as app.core.database)."""
    for prefix in ("postgres://", "postgresql://", "postgresql+psycopg://"):
        if url.startswith(prefix):
            return "postgresql+psycopg2://" + url[len(prefix):]
    return url


def to_jsonable(value: Any) -> Any:
    """Convert DB values that json cannot encode natively."""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, bytes):
        return value.hex()
    return value


def backup(database_url: str, out_root: Path) -> Path:
    """Dump all tables to ``out_root/<timestamp>/`` and return that folder."""
    engine = create_engine(normalize_url(database_url))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = out_root / stamp
    out_dir.mkdir(parents=True, exist_ok=False)

    metadata = MetaData()
    metadata.reflect(bind=engine)
    manifest: dict[str, Any] = {
        "created_at_utc": stamp,
        "db_host": urlparse(database_url).hostname,
        "dialect": engine.dialect.name,
        "tables": {},
    }

    with engine.connect() as conn:
        if engine.dialect.name == "postgresql":
            conn.execute(text("SET TRANSACTION READ ONLY"))
        for table in metadata.sorted_tables:
            rows = [
                {k: to_jsonable(v) for k, v in row._mapping.items()}
                for row in conn.execute(table.select())
            ]
            (out_dir / f"{table.name}.json").write_text(
                json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            manifest["tables"][table.name] = len(rows)
            print(f"  {table.name}: {len(rows)} rows")
        conn.rollback()

    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    engine.dispose()
    return out_dir


def main() -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Read-only JSON backup of the attendance database.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Parent folder for backups")
    args = parser.parse_args()

    url = os.environ.get("BACKUP_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not url:
        print("Set BACKUP_DATABASE_URL (or DATABASE_URL) to the database to back up.", file=sys.stderr)
        return 2
    print(f"Backing up database on host '{urlparse(url).hostname}' ...")
    out_dir = backup(url, args.out)
    print(f"Done: {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
