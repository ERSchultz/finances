import json
import sqlite3
from pathlib import Path

from finances import config, db

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "v2.json").read_text())


def test_cents():
    assert db.cents("-33.29") == -3329
    assert db.cents("100.2") == 10020
    assert db.cents("0.29") == 29


def test_old_database_upgrades_and_keeps_rows():
    old = sqlite3.connect(config.DB_FILE)
    old.executescript(db.MIGRATIONS[0])
    old.execute("INSERT INTO transactions (account_id, id, category) VALUES ('a', 't', 'Food')")
    old.commit()
    old.close()
    con = db.connect()
    assert con.execute("PRAGMA user_version").fetchone()[0] == len(db.MIGRATIONS)
    assert con.execute("SELECT category, source FROM transactions").fetchone() == ("Food", "simplefin")


def test_resync_is_idempotent_and_keeps_category_and_first_seen():
    con = db.connect()
    assert db.store(con, FIXTURE, seen_at=100) == {"accounts": 2, "new": 2, "updated": 0}
    con.execute("UPDATE transactions SET category='Food' WHERE id='TRN-1'")
    assert db.store(con, FIXTURE, seen_at=200) == {"accounts": 2, "new": 0, "updated": 2}
    assert con.execute("SELECT category, first_seen, last_seen FROM transactions "
                       "WHERE id='TRN-1'").fetchone() == ("Food", 100, 200)
    assert con.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 2


def test_optional_fields_connections_and_pending():
    con = db.connect()
    pending = {"id": "TRN-P", "posted": 0, "amount": "-1.00", "pending": True}
    data = json.loads(json.dumps(FIXTURE))
    data["accounts"][0]["transactions"].append(pending)
    db.store(con, data)
    assert con.execute("SELECT org, available_balance_cents FROM accounts WHERE id='ACT-1'"
                       ).fetchone() == ("Example Bank", 7523)
    assert con.execute("SELECT transacted_at, extra FROM transactions WHERE id='TRN-1'"
                       ).fetchone() == (1759800000, '{"category": "food"}')
    assert con.execute("SELECT transacted_at, extra FROM transactions WHERE id='TRN-2'"
                       ).fetchone() == (None, None)
    assert con.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 2


def test_v1_org_name():
    con = db.connect()
    db.store(con, {"accounts": [{"id": "A", "balance": "1.00", "org": {"name": "Old Bank"}}]})
    assert con.execute("SELECT org FROM accounts").fetchone() == ("Old Bank",)
