import os
from datetime import date

import openpyxl

from finances import db, export, manual, workbook


def seed():
    manual.add("10", "lunch", category="Food", day=date(2026, 10, 1))
    manual.add("30", "shirt", category="Misc", day=date(2026, 10, 1))
    manual.add("5", "unsorted", day=date(2026, 10, 1))
    con = db.connect()
    con.execute("UPDATE transactions SET budget_month = '2026-12' WHERE description = 'shirt'")
    con.commit()
    con.close()


def test_workbook_has_three_sheets_and_all_rows():
    seed()
    export.run()
    book = openpyxl.load_workbook(workbook.workbook_file())
    assert book.sheetnames == ["Month", "By month", "Transactions"]  # no balances yet
    rows = list(book["Transactions"].iter_rows(min_row=2, values_only=True))
    assert len(rows) == 3
    shirt = next(r for r in rows if r[4] == "shirt")
    assert shirt[1] == "2026-12" and shirt[11] == 202612 and shirt[2] == 30
    month = book["Month"]
    labels = [month.cell(row=r, column=1).value for r in range(8, 25)]
    assert "Food" in labels and "Subscriptions" in labels
    assert "Fixed (other)" not in labels  # nothing is categorized as plain Fixed
    assert 'SUMIFS' in month["B8"].value
    matrix = book["By month"]
    column_a = {matrix.cell(row=r, column=1).value: r for r in range(1, 25)}
    savings = column_a["Savings (target income - spending)"]
    assert matrix["B2"].value == 5000
    assert matrix.cell(row=savings, column=2).value == f"=$B$2-B{column_a['Total spending']}"


def test_by_month_skips_a_first_month_that_starts_midway():
    rows = [[date(2026, 9, 10), "2026-09"], [date(2026, 10, 1), "2026-10"], [date(2026, 11, 2), "2026-11"]]
    assert workbook._full_months(rows, ["2026-09", "2026-10", "2026-11"]) == ["2026-10", "2026-11"]
    rows[0][0] = date(2026, 9, 1)
    assert workbook._full_months(rows, ["2026-09", "2026-10", "2026-11"])[0] == "2026-09"


def test_open_workbook_does_not_break_the_refresh(monkeypatch, capsys):
    seed()

    def locked(src, dst):
        raise PermissionError("open in Excel")

    monkeypatch.setattr(os, "replace", locked)
    assert export.run() == 3  # the CSV is still written
    assert "open in Excel" in capsys.readouterr().out
    assert export.transactions_file().exists()
    assert not list(export.config.EXPORT_DIR.glob("~*"))  # no stray temp file


def test_net_worth_sheet_lists_accounts_and_history():
    seed()
    con = db.connect()
    for acct, name, kind, cents in (("c", "Checking", "checking", 100000), ("r", "Roth", "investment", 500000),
                                    ("v", "Visa", "credit", -20000)):
        con.execute("INSERT INTO accounts (id, name, org, kind, include) VALUES (?, ?, 'Bank', ?, 0)",
                    (acct, name, kind))
        for day, scale in (("2026-12-01", 1), ("2026-12-02", 2)):
            con.execute("INSERT INTO balance_history (account_id, day, balance_cents) VALUES (?, ?, ?)",
                        (acct, day, cents * scale))
    con.commit()
    con.close()
    export.run()
    book = openpyxl.load_workbook(workbook.workbook_file())
    assert book.sheetnames == ["Month", "By month", "Net worth", "Transactions"]
    sheet = book["Net worth"]
    values = [[c.value for c in row] for row in sheet.iter_rows(min_row=1, max_row=30)]
    flat = [v for row in values for v in row]
    assert "Roth" in flat and 10000.0 in flat           # latest Roth balance, dollars
    history = [r for r in values if r[0] in ("2026-12-01", "2026-12-02")]
    assert [r[-1] for r in history] == [5800.0, 11600.0]   # net worth per day
    assert len(sheet._charts) == 1
