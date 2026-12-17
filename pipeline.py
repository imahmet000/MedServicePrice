"""Main scenario, wired end to end:

    JSON file -> validation -> adapter review -> import (PostgreSQL) -> catalog read

Interface:
    run_import_scenario(db, path, sources) -> dict
        {"ok": True,  "stage": "catalog", "imported": int, "offers_visible": int, "clinic": key}
        {"ok": False, "stage": <failing stage>, "error": <text>}
Never raises for bad input or a failing component: the failure is returned with the stage name,
the transaction is rolled back (old prices stay) and the failure is written to import_runs.
"""
import json
from pathlib import Path

import psycopg2

from catalog import fetch_clinic
from parsers.adapters import ADAPTERS
from parsers.refresh_sources import finish, import_batch, register, start_run
from parsers.validation import validate_batch


def _fail(stage, error):
    return {"ok": False, "stage": stage, "error": f"{type(error).__name__}: {error}"}


def run_import_scenario(db, path, sources):
    # 1. load: file component
    try:
        batch = json.loads(Path(path).read_text())
    except (OSError, ValueError) as e:
        return _fail("load", e)
    if not isinstance(batch, dict):
        return _fail("load", ValueError("snapshot must be a JSON object"))
    matches = [s for s in sources if s["key"] == batch.get("source_key") and s["mode"] == "manual"]
    if len(matches) != 1:
        return _fail("load", ValueError("unknown or non-manual source: %r" % batch.get("source_key")))
    source = matches[0]
    # 2. validation + adapter review: pure functions, no database touched yet
    try:
        validate_batch(batch, source)
        ADAPTERS[source["adapter"]].review(batch)
    except (ValueError, KeyError, TypeError) as e:
        return _fail("validate", e)
    # 3. import: database component, transactional
    run = None
    try:
        clinic = register(db, source)
        run = start_run(db, source)
        count = import_batch(db, source, batch, clinic, run)
    except (psycopg2.Error, ValueError, KeyError, TypeError) as e:
        try:
            db.rollback()
            if run is not None:
                finish(db, run, "failed", str(e))
        except psycopg2.Error:
            pass  # database is down: nothing more to record
        return _fail("import", e)
    # 4. catalog read-back: proves the saved data is visible to the other component
    try:
        detail = fetch_clinic(db, source["clinic"]["key"])
    except psycopg2.Error as e:
        return _fail("catalog", e)
    if detail is None:
        return _fail("catalog", LookupError("clinic not visible after import"))
    visible = sum(1 for o in detail["offers"] if o["available"])
    return {"ok": True, "stage": "catalog", "imported": count, "offers_visible": visible,
            "clinic": source["clinic"]["key"]}
