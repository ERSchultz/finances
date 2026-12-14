import csv

import pytest

from finances import categorize, db, review


def setup():
    con = db.connect()
    con.execute("INSERT INTO accounts (id, name, kind, counts_as_spending) VALUES ('a','Card','credit',1)")
    for txn_id, description in (("food", "SAFEWAY"), ("bar", "BAR BREWING"), ("lyft", "LYFT *1 RIDE"),
                                ("unknown", "SOMETHING NEW")):
        con.execute("INSERT INTO transactions (account_id, id, posted, amount_cents, description) "
                    "VALUES ('a', ?, 1760000000, -500, ?)", (txn_id, description))
    categorize.apply(con)
    return con


def categories(con):
    return dict(con.execute("SELECT id, category FROM transactions"))


def fill(answers):
    rows = review._read()
    for row in rows:
        row["category"] = answers.get(row["description"], "")
    with open(review.review_file(), "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=review.FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def test_social_and_mixed_merchants_are_only_suggested():
    con = setup()
    assert categories(con) == {"food": "Food", "bar": None, "lyft": None, "unknown": None}
    assert dict(con.execute("SELECT id, suggested_category FROM transactions WHERE category IS NULL")
                ) == {"bar": "Social", "lyft": "Transportation", "unknown": None}


def test_review_round_trip_survives_rebuild():
    con = setup()
    review.export()
    fill({"BAR BREWING": "y", "SOMETHING NEW": "misc"})
    with pytest.raises(SystemExit, match="not saved"):
        review.export()  # would erase the answers
    review.apply()
    assert categories(con) == {"food": "Food", "bar": "Social", "lyft": None, "unknown": "Misc"}
    con.execute("UPDATE transactions SET category=NULL, category_source=NULL")
    categorize.apply(con)
    assert categories(con)["bar"] == "Social"


def test_bad_category_saves_nothing():
    con = setup()
    review.export()
    fill({"BAR BREWING": "y", "SOMETHING NEW": "Fud"})
    with pytest.raises(SystemExit, match="Nothing saved"):
        review.apply()
    assert categories(con)["bar"] is None


def test_export_for_excel():
    from finances import export
    con = setup()
    con.execute("UPDATE accounts SET include = 1")
    con.commit()
    review.export()
    fill({"BAR BREWING": "y"})
    review.apply()  # also refreshes the export
    lines = export.transactions_file().read_text(encoding="utf-8-sig").splitlines()
    assert lines[0].split(",")[:3] == ["date", "month", "amount"]
    assert len(lines) == 5  # header + 4 transactions
    by_desc = {r["description"]: r for r in csv.DictReader(lines)}
    assert by_desc["SAFEWAY"]["amount"] == "5.00"  # spending is positive
    assert by_desc["SAFEWAY"]["category"] == "Food"
    assert by_desc["BAR BREWING"]["category"] == "Social"
    assert by_desc["LYFT *1 RIDE"]["category"] == "Uncategorized"
    assert by_desc["SAFEWAY"]["month"] == "2025-10"
