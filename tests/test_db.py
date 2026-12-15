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


def test_balance_history_one_row_per_account_per_day_last_sync_wins():
    con = db.connect()
    day1, day2 = 1760000000, 1760000000 + 2 * 86400
    db.store(con, FIXTURE, seen_at=day1)
    changed = json.loads(json.dumps(FIXTURE))
    changed["accounts"][0]["balance"] = "110.00"
    db.store(con, changed, seen_at=day1 + 60)   # same day: replaces
    db.store(con, changed, seen_at=day2)        # later day: new row
    assert con.execute("SELECT COUNT(*) FROM balance_history").fetchone()[0] == 4
    assert con.execute("SELECT COUNT(*) FROM balance_history WHERE account_id='ACT-1'"
                       ).fetchone()[0] == 2
    assert con.execute("SELECT balance_cents, available_balance_cents FROM balance_history "
                       "WHERE account_id='ACT-1' ORDER BY day LIMIT 1").fetchone() == (11000, 7523)


def test_balance_history_covers_excluded_accounts_and_skips_manual():
    con = db.connect()
    con.execute("INSERT INTO accounts (id, name, include) VALUES ('ACT-1', 'Roth', 0)")
    con.execute("INSERT INTO accounts (id, name, source) VALUES ('manual-cash', 'Cash', 'manual')")
    db.store(con, FIXTURE, seen_at=100)
    ids = {r[0] for r in con.execute("SELECT account_id FROM balance_history")}
    assert ids == {"ACT-1", "ACT-2"}
    assert con.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 0


def test_migration_backfills_balance_history():
    old = sqlite3.connect(config.DB_FILE)
    for script in db.MIGRATIONS[:8]:
        old.executescript(script)
    old.execute("PRAGMA user_version = 8")
    old.execute("INSERT INTO accounts (id, balance_cents, last_seen) VALUES ('a', 500, 1760000000)")
    old.execute("INSERT INTO accounts (id) VALUES ('manual')")
    old.commit()
    old.close()
    con = db.connect()
    assert con.execute("SELECT account_id, balance_cents FROM balance_history").fetchall() \
        == [("a", 500)]


def _with_holdings(items):
    data = json.loads(json.dumps(FIXTURE))
    data["accounts"][0]["holdings"] = items
    return data


POSITIONS = [
    {"id": "H1", "symbol": "VTI", "description": "Total Market", "shares": "1.500",
     "market_value": "300.25", "cost_basis": "0.00"},
    {"id": "H2", "symbol": "", "description": "Cash fund", "shares": "50", "market_value": "50.00"},
]


def test_holdings_snapshot_replaces_same_day_and_keeps_history():
    con = db.connect()
    db.store(con, _with_holdings(POSITIONS), seen_at=1760000000)
    db.store(con, _with_holdings(POSITIONS[:1]), seen_at=1760000060)    # same day: sold the fund
    db.store(con, _with_holdings(POSITIONS), seen_at=1760000000 + 2 * 86400)
    assert con.execute("SELECT COUNT(*) FROM holdings_history").fetchone()[0] == 3
    assert con.execute("SELECT shares, market_value_cents, cost_basis_cents FROM holdings_history "
                       "WHERE symbol='VTI' ORDER BY day LIMIT 1").fetchone() == ("1.500", 30025, None)


def test_missing_holdings_key_leaves_snapshot_alone_and_empty_list_clears_today():
    con = db.connect()
    db.store(con, _with_holdings(POSITIONS), seen_at=1760000000)
    db.store(con, FIXTURE, seen_at=1760000060)                          # no holdings key
    assert con.execute("SELECT COUNT(*) FROM holdings_history").fetchone()[0] == 2
    db.store(con, _with_holdings([]), seen_at=1760000120)               # key present, nothing held
    assert con.execute("SELECT COUNT(*) FROM holdings_history").fetchone()[0] == 0
