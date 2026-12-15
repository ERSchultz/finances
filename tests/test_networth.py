from finances import db, networth


def _snap(con, account, day, cents):
    con.execute("INSERT INTO balance_history (account_id, day, balance_cents) VALUES (?, ?, ?)",
                (account, day, cents))


def _setup():
    con = db.connect()
    for acct, name, kind in (("c", "Checking", "checking"), ("r", "Roth", "investment"),
                             ("v", "Visa", "credit"), ("n", "New IRA", "investment")):
        con.execute("INSERT INTO accounts (id, name, org, kind) VALUES (?, ?, 'Bank', ?)",
                    (acct, name, kind))
    return con


def test_net_worth_totals_sections_and_change():
    con = _setup()
    _snap(con, "c", "2026-11-01", 100000)
    _snap(con, "r", "2026-11-01", 500000)
    _snap(con, "v", "2026-11-01", -20000)
    _snap(con, "c", "2026-12-01", 150000)
    _snap(con, "r", "2026-12-01", 550000)
    _snap(con, "v", "2026-12-01", -10000)
    _snap(con, "n", "2026-12-01", 1000)      # linked after the comparison date
    text = networth.build(con, 30)
    assert "Net worth as of 2026-12-01" in text
    assert "Net worth       " in text and "6,910.00" in text   # 1500+5500-100+10
    assert "Debts" in text and "-100.00" in text
    assert "Change since 2026-11-01: +1,100.00 (1 newer accounts left out)" in text


def test_no_history_message_and_stale_account():
    con = _setup()
    assert "No balances yet" in networth.build(con)
    _snap(con, "c", "2026-12-10", 100)
    _snap(con, "r", "2026-12-01", 200)      # not refreshed for 9 days
    _snap(con, "v", "2026-12-10", -50)
    text = networth.build(con, 30)
    assert text.count("last seen") == 1 and "(last seen 2026-12-01)" in text
    assert "No snapshot from 30 days ago yet; history starts 2026-12-01." in text
