"""Shared database configuration; never log credentials."""
import os
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parent


def connection():
    url = os.environ.get("DATABASE_URL")
    if not url:
        path = ROOT / ".local/database_url"
        if not path.exists():
            raise RuntimeError("Set DATABASE_URL or run scripts/setup_local.py")
        url = path.read_text().strip()
    return psycopg2.connect(url, connect_timeout=5)


def migrate(db):
    """Baseline plus numbered migrations, atomically, with a cross-process lock."""
    with db, db.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(73031001)")
        cur.execute((ROOT / "schema.sql").read_text())
        cur.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())")
        for path in sorted((ROOT / "migrations").glob("*.sql")):
            cur.execute("SELECT 1 FROM schema_migrations WHERE version=%s", (path.name,))
            if not cur.fetchone():
                cur.execute(path.read_text())
                cur.execute("INSERT INTO schema_migrations(version) VALUES (%s)", (path.name,))
