import sqlite3

from finances import backup, config


def make_db(value):
    con = sqlite3.connect(config.DB_FILE)
    con.execute("CREATE TABLE IF NOT EXISTS t (v)")
    con.execute("DELETE FROM t")
    con.execute("INSERT INTO t VALUES (?)", (value,))
    con.commit()
    con.close()


def read_db():
    con = sqlite3.connect(config.DB_FILE)
    try:
        return con.execute("SELECT v FROM t").fetchone()[0]
    finally:
        con.close()


def test_backup_and_restore_round_trip():
    make_db("original")
    snapshot = backup.backup()
    make_db("changed")
    backup.restore(snapshot)
    assert read_db() == "original"
    assert list(config.DATA_DIR.glob("finance.db.before-restore-*"))


def test_prune_keeps_recent_and_one_per_month():
    config.BACKUP_DIR.mkdir()
    for month in (1, 2):
        for day in range(1, 21):
            (config.BACKUP_DIR / f"finance-2026{month:02}{day:02}-000000.db.gz").touch()
    backup.prune()
    names = sorted(f.name for f in config.BACKUP_DIR.iterdir())
    assert len(names) == 15  # 14 newest from February, plus January's last
    assert names[0] == "finance-20260120-000000.db.gz"
