"""Compressed database snapshots in OneDrive."""
import gzip
import shutil
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path

from . import config

KEEP_RECENT = 14  # plus the newest snapshot of every month


def backup() -> Path:
    """Write a consistent, gzipped snapshot of the database and prune old ones."""
    config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    dest = config.BACKUP_DIR / f"finance-{datetime.now():%Y%m%d-%H%M%S}.db.gz"
    with tempfile.TemporaryDirectory() as tmp:
        snapshot = Path(tmp) / "snapshot.db"
        src = sqlite3.connect(config.DB_FILE)
        out = sqlite3.connect(snapshot)
        try:
            src.backup(out)
        finally:
            out.close()
            src.close()
        partial = dest.with_name(dest.name + ".partial")
        with open(snapshot, "rb") as f, gzip.open(partial, "wb") as gz:
            shutil.copyfileobj(f, gz)
        partial.replace(dest)
    prune()
    return dest


def prune() -> None:
    files = sorted(config.BACKUP_DIR.glob("finance-*.db.gz"), reverse=True)
    keep = set(files[:KEEP_RECENT])
    months = set()
    for f in files:  # newest first
        month = f.name[len("finance-"):][:6]
        if month not in months:
            months.add(month)
            keep.add(f)
    for f in files:
        if f not in keep:
            f.unlink()


def restore(path: Path) -> None:
    """Replace the database with a snapshot. The current database is set aside, not deleted."""
    config.DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    incoming = config.DB_FILE.with_name("finance.db.restoring")
    with gzip.open(path, "rb") as gz, open(incoming, "wb") as f:
        shutil.copyfileobj(gz, f)
    con = sqlite3.connect(incoming)
    try:
        result = con.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        con.close()
    if result != "ok":
        incoming.unlink()
        raise SystemExit(f"Backup failed integrity check: {result}")
    if config.DB_FILE.exists():
        aside = config.DB_FILE.with_name(f"finance.db.before-restore-{datetime.now():%Y%m%d-%H%M%S}")
        config.DB_FILE.replace(aside)
        print(f"Previous database kept at {aside}")
    incoming.replace(config.DB_FILE)
    print(f"Restored {path} to {config.DB_FILE}")
