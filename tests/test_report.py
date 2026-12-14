from finances import categorize, db, report


def test_merchant_names_collapse():
    assert report.merchant("SQ *COLECTIVO WILLY ST") == "COLECTIVO WILLY ST"
    assert report.merchant("CULVERS #1166") == report.merchant("CULVERS 1166") == "CULVERS"
    assert report.month_before("2026-01") == "2025-12"


def test_report_totals_and_exclusions():
    con = db.connect()
    con.execute("INSERT INTO accounts (id, name, kind, include, counts_as_spending) "
                "VALUES ('a','Card','credit',1,1)")
    for txn_id, posted, cents, description, category in (
            ("f1", 1763000000, -1000, "SAFEWAY", "Food"),    # Nov 2025
            ("f2", 1763000000, 300, "SAFEWAY", "Food"),      # refund
            ("f3", 1760000000, -500, "SAFEWAY", "Food"),     # Oct 2025
            ("t1", 1763000000, -9999, "CARD PAYMENT", "Card Payment"),
            ("u1", 1763000000, -700, "SOMETHING NEW", None)):
        con.execute("INSERT INTO transactions (account_id, id, posted, amount_cents, description, "
                    "category) VALUES ('a', ?, ?, ?, ?, ?)", (txn_id, posted, cents, description, category))
    text = report.build(con, "2025-11")
    food = next(line for line in text.splitlines() if line.startswith("Food"))
    assert "7.00" in food and "+2.00" in food and "400.00" in food
    assert "99.99" not in text            # excluded
    assert "1 uncategorized transactions, 7.00" in text
