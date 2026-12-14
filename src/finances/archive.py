"""Raw SimpleFIN responses, kept so nothing has to be fetched twice.

Lives in AppData\\Local (full bank data: never in OneDrive or git).
"""
import gzip
import json
import time
from datetime import datetime
from pathlib import Path

from . import categorize, config, db


def raw_dir() -> Path:
    return config.DATA_DIR / "raw"


def save(params: dict, status: int, body: str) -> Path:
    raw_dir().mkdir(parents=True, exist_ok=True)
    path = raw_dir() / f"{datetime.now():%Y%m%d-%H%M%S-%f}.json.gz"
    record = {"fetched_at": int(time.time()), "params": params, "status": status, "body": body}
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump(record, f)
    return path


def replay() -> None:
    """Rebuild database rows from every archived response, oldest first. No API calls."""
    con = db.connect()
    files = sorted(raw_dir().glob("*.json.gz"))
    used = 0
    for path in files:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            record = json.load(f)
        if record["status"] != 200:
            continue
        db.store(con, json.loads(record["body"]), seen_at=record["fetched_at"])
        used += 1
    categorize.apply(con)
    total = con.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    con.close()
    print(f"Replayed {used} of {len(files)} archived responses; database has {total} transactions.")
