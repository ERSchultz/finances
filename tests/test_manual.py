from datetime import date

import pytest

from finances import db, export, manual, report, sync
from helpers import FIXTURE_TEXT, fake_bridge


def rows():
    con = db.connect()
    out = con.execute("SELECT account_id, amount_cents, category, category_source, source "
                      "FROM transactions").fetchall()
    con.close()
    return out


def test_add_cash_and_venmo_with_spending_sign():
    manual.add("80", "barbell", category="misc", day=date(2026, 11, 14))
    manual.add("-12.50", "returned lamp", paid="venmo", category="Misc", day=date(2026, 11, 15))
    assert sorted(rows()) == [("manual-cash", -8000, "Misc", "user", "manual"),
                              ("manual-venmo", 1250, "Misc", "user", "manual")]
    con = db.connect()
    assert "Misc" in report.build(con, "2026-11") and "67.50" in report.build(con, "2026-11")
    con.close()
    assert export.transactions_file().read_text(encoding="utf-8-sig").count("barbell") == 1


def test_without_category_goes_to_review(capsys):
    manual.add("5", "mystery")
    assert rows()[0][2] is None
    assert "needs a category" in capsys.readouterr().out


def test_bad_input_changes_nothing():
    for args in (("abc", "x"), ("0", "x")):
        with pytest.raises(SystemExit):
            manual.add(*args)
    with pytest.raises(SystemExit, match="Unknown category"):
        manual.add("5", "x", category="Nope")
    assert rows() == []


def test_sync_leaves_manual_entries_alone(monkeypatch):
    manual.add("5", "cash thing", category="Food")
    fake_bridge(monkeypatch, FIXTURE_TEXT)
    with pytest.raises(SystemExit):  # the fixture reports a bank error
        sync.sync(7)
    assert [r for r in rows() if r[4] == "manual"] == [("manual-cash", -500, "Food", "user", "manual")]
    assert any(r[4] == "simplefin" for r in rows())


def test_remove_only_manual_entries():
    manual.add("5", "cash thing", category="Food")
    con = db.connect()
    txn_id = con.execute("SELECT id FROM transactions").fetchone()[0]
    con.execute("INSERT INTO transactions (account_id, id, posted, amount_cents) VALUES ('bank','b1',1,-1)")
    con.commit()
    con.close()
    with pytest.raises(SystemExit):
        manual.remove("b1")
    manual.remove(txn_id)
    assert [r[0] for r in rows()] == ["bank"]
