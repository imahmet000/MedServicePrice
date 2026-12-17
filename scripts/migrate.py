"""Apply non-destructive migrations to the configured PostgreSQL database."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from db import connection, migrate

if __name__ == "__main__":
    db = connection()
    try:
        migrate(db)
        print("Migrations applied.")
    finally:
        db.close()
