from datetime import datetime

import pytest

from finances import db, export, move, report

NOV_29 = int(datetime(2026, 11, 29, 12).timestamp())
NOV_20 = int(datetime(2026, 11, 20, 12).timestamp())


def setup():
    con = db.connect()
    con.execute("INSERT INTO accounts (id, name, kind, include, counts_as_spending) "
                "VALUES ('a','Card','credit',1,1)")
    for txn_id, when, cents, description in (("e", NOV_29, -36233, "Etsy.com*Decor"),
                                             ("w1", NOV_29, -4219, "WALMART"),
                                             ("w2", NOV_20, -1000, "WALMART")):
        con.execute("INSERT INTO transactions (account_id, id, posted, transacted_at, amount_cents, "
                    "description, category, category_source) VALUES ('a', ?, ?, ?, ?, ?, 'Misc', 'user')",
                    (txn_id, when, when, cents, description))
    con.commit()
    return con


def misc(con, month):
    line = next(line for line in report.build(con, month).splitlines() if line.startswith("Misc"))
    return float(line.split()[1].replace(",", ""))


def test_move_and_clear():
    con = setup()
    assert misc(con, "2026-11") == 414.52
    move.run("2026-12", ["etsy"])
    assert misc(con, "2026-11") == 52.19
    assert misc(con, "2026-12") == 362.33
    # the real date is untouched; the export's month column follows the override
    csv_text = export.transactions_file().read_text(encoding="utf-8-sig")
    assert "2026-11-29,2026-12,362.33" in csv_text
    move.run("clear", ["etsy"])
    assert misc(con, "2026-11") == 414.52


def test_ambiguous_match_moves_nothing_until_narrowed(capsys):
    con = setup()
    with pytest.raises(SystemExit, match="2 transactions match"):
        move.run("2026-12", ["walmart"])
    assert con.execute("SELECT COUNT(*) FROM transactions WHERE budget_month IS NOT NULL").fetchone()[0] == 0
    from datetime import date
    move.run("2026-12", ["walmart"], day=date(2026, 11, 29))
    assert dict(con.execute("SELECT id, budget_month FROM transactions")) == {"e": None, "w1": "2026-12",
                                                                              "w2": None}


def test_by_key_and_bad_input():
    con = setup()
    from finances.review import _key
    move.run("2026-12", [_key("a", "w2")])
    assert con.execute("SELECT budget_month FROM transactions WHERE id='w2'").fetchone()[0] == "2026-12"
    for args in (("12/2026", ["etsy"]), ("2026-13", ["etsy"]), ("2026-12", ["nothing here"])):
        with pytest.raises(SystemExit):
            move.run(*args)
