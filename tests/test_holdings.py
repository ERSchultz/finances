from finances import db, holdings


def _add(con, account, day, symbol, shares, cents):
    con.execute("INSERT INTO holdings_history (account_id, day, symbol, shares, market_value_cents) "
                "VALUES (?, ?, ?, ?, ?)", (account, day, symbol, shares, cents))


def test_report_per_account_and_overall_allocation_uses_latest_snapshot():
    con = db.connect()
    con.execute("INSERT INTO accounts (id, name, org) VALUES ('r', 'Roth', 'Broker')")
    con.execute("INSERT INTO accounts (id, name, org) VALUES ('b', 'Brokerage', 'Broker')")
    _add(con, "r", "2026-12-01", "OLD", "1", 999900)      # superseded by the newer snapshot
    _add(con, "r", "2026-12-10", "VTI", "2", 30000)
    _add(con, "r", "2026-12-10", "BND", "5", 10000)
    _add(con, "b", "2026-12-10", "VTI", "1", 10000)
    text = holdings.build(con)
    assert "OLD" not in text
    assert "Broker Roth  400.00" in text and "75.0%" in text           # VTI 300 of 400
    overall = text.split("Allocation across all accounts")[1]
    assert "VTI" in overall and "400.00" in overall and "80.0%" in overall   # 400 of 500
    assert "Total" in overall and "500.00" in overall


def test_no_holdings_message():
    assert "No holdings yet" in holdings.build(db.connect())


def test_report_flags_balance_not_covered_by_positions():
    con = db.connect()
    con.execute("INSERT INTO accounts (id, name, org, balance_cents) VALUES ('r', 'Roth', 'B', 100000)")
    con.execute("INSERT INTO accounts (id, name, org, balance_cents) VALUES ('s', 'Same', 'B', 5000)")
    _add(con, "r", "2026-12-10", "VTI", "2", 30000)
    _add(con, "s", "2026-12-10", "VTI", "1", 5000)
    text = holdings.build(con)
    assert "! Account balance is 1,000.00; 700.00 is not covered" in text
    assert text.count("!") == 1
