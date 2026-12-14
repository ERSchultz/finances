"""Generate the sample outputs in examples/ from entirely made-up data.

Usage: python tools/make_demo.py

Builds a fake SimpleFIN response (three invented accounts, Aug-Nov 2026), loads it into a throwaway
database, applies the generic rules in rules.example/, and writes the same files the real tool
produces. Nothing here touches your real database, rules or network. Output is deterministic.
"""
import csv
import os
import random
import shutil
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "examples"
WORK = Path(tempfile.mkdtemp(prefix="finances-demo-"))

# Must be set before the package is imported: config reads them once.
os.environ.update(FINANCES_DATA_DIR=str(WORK / "data"), FINANCES_EXPORT_DIR=str(WORK / "exports"),
                  FINANCES_BACKUP_DIR=str(WORK / "backups"), FINANCES_RULES_DIR=str(REPO / "rules.example"))
sys.path.insert(0, str(REPO / "src"))

from finances import categorize, db, export, report, review  # noqa: E402

MONTHS = [(2026, 8), (2026, 9), (2026, 10), (2026, 11)]
rng = random.Random(42)


def ts(year, month, day):
    return int(datetime(year, month, day, 12, tzinfo=timezone.utc).timestamp())


# (description, low, high, how many per month, account)
SPENDING = [
    ("SAFEWAY #1234", 25, 95, 4, "card"), ("TRADER JOE'S #55", 20, 70, 3, "card"),
    ("WHOLE FOODS MKT", 15, 60, 2, "card"), ("CHIPOTLE 2210", 11, 24, 3, "card"),
    ("MCDONALD'S F1234", 6, 16, 2, "card"), ("TARGET 00012345", 15, 120, 2, "card"),
    ("EXXON 4455", 30, 55, 2, "card"), ("SHELL OIL 5566", 28, 52, 1, "card"),
    ("DOWNTOWN PARKING", 4, 18, 2, "card"), ("LYFT *RIDE", 9, 32, 2, "card"),
    ("RIVER CITY BREWING", 18, 55, 3, "card"), ("THE LOCAL PUB", 15, 48, 2, "card"),
    ("TOTAL WINE & MORE", 22, 70, 1, "card"), ("CINEMA 12", 12, 32, 1, "card"),
    ("AMAZON MKTPLACE", 12, 90, 3, "card"), ("HOME DEPOT 1002", 8, 85, 1, "card"),
    ("USPS PO 123456", 5, 14, 1, "card"), ("CORNER BAKERY CAFE", 7, 21, 2, "card"),
]
MONTHLY = [  # (day, description, amount, account), amount negative = money out
    (1, "JANE LANDLORD", -1450.00, "checking"),
    (6, "CITY ELECTRIC UTIL PMT", -61.40, "checking"),
    (8, "STATE FARM INSURANCE", -112.00, "checking"),
    (3, "NETFLIX.COM", -15.49, "card"), (3, "SPOTIFY USA", -11.99, "card"),
    (3, "APPLE.COM/BILL", -2.99, "card"),
    (14, "ACH Deposit EXAMPLE CORP PAYROLL", 2480.00, "checking"),
    (28, "ACH Deposit EXAMPLE CORP PAYROLL", 2480.00, "checking"),
    (30, "Monthly Interest Paid", 1.87, "savings"),
    (20, "ACH Withdrawal CHASE CREDIT CRD EPAY", None, "checking"),  # filled in: the month's card total
    (20, "Payment Thank You-Mobile", None, "card"),
    (12, "Online banking Transfer Funds Transfer to savings", -200.00, "checking"),
    (12, "Online banking Deposit Funds Transfer from checking", 200.00, "savings"),
]
ONE_OFFS = [  # things the rules do not know, so they land in review.csv
    (2026, 9, 17, "KOWALSKI HARDWARE", -23.18), (2026, 10, 9, "LITTLE THAI KITCHEN", -34.50),
    (2026, 10, 22, "CITY BIKE CO", -86.00), (2026, 11, 5, "RIVERSIDE DENTAL", -120.00),
    (2026, 11, 19, "SQ *FARMERS MARKET", -18.75),
]


def build_transactions():
    txns = {"checking": [], "savings": [], "card": []}
    counter = 0

    def add(account, year, month, day, description, amount):
        nonlocal counter
        counter += 1
        txns[account].append({"id": f"DEMO-{counter:04d}", "posted": ts(year, month, day),
                              "amount": f"{amount:.2f}", "description": description})

    for year, month in MONTHS:
        card_total = 0.0
        for description, low, high, count, account in SPENDING:
            for _ in range(count):
                amount = round(rng.uniform(low, high), 2)
                card_total += amount
                add(account, year, month, rng.randint(2, 27), description, -amount)
        for day, description, amount, account in MONTHLY:
            if amount is None:
                amount = -round(card_total) if account == "checking" else round(card_total)
            add(account, year, month, day, description, amount)
    for year, month, day, description, amount in ONE_OFFS:
        add("card", year, month, day, description, amount)
    return txns


def fake_response(txns):
    return {"errlist": [], "connections": [
        {"conn_id": "CON-DEMO", "name": "Example Bank", "org_id": "demo.example", "org_url": "https://bank.example",
         "sfin_url": "https://bridge.example/simplefin"}],
        "accounts": [
            {"id": "ACT-CHK", "name": "Everyday Checking", "conn_id": "CON-DEMO", "currency": "USD",
             "balance": "3120.55", "balance-date": ts(2026, 11, 30), "transactions": txns["checking"]},
            {"id": "ACT-SAV", "name": "Rainy Day Savings", "conn_id": "CON-DEMO", "currency": "USD",
             "balance": "5812.30", "balance-date": ts(2026, 11, 30), "transactions": txns["savings"]},
            {"id": "ACT-CC", "name": "Rewards Visa", "conn_id": "CON-DEMO", "currency": "USD",
             "balance": "-14.00", "balance-date": ts(2026, 11, 30), "transactions": txns["card"]},
        ]}


def main():
    con = db.connect()
    # Declare account kinds first, as `set-account` does, so rules apply (a fresh install asks you to).
    for account_id, name, kind, counts in (("ACT-CHK", "Everyday Checking", "checking", 1),
                                           ("ACT-SAV", "Rainy Day Savings", "savings", 0),
                                           ("ACT-CC", "Rewards Visa", "credit", 1)):
        con.execute("INSERT INTO accounts (id, name, kind, include, counts_as_spending) VALUES (?,?,?,1,?)",
                    (account_id, name, kind, counts))
    db.store(con, fake_response(build_transactions()), seen_at=ts(2026, 11, 30))
    categorize.apply(con)
    now = int(time.time())
    con.execute("INSERT INTO sync_runs (command, started_at, finished_at, outcome) VALUES ('sync', ?, ?, 'ok')",
                (now, now))
    con.commit()
    export.run(con)
    con.close()
    review.export()
    # What review.csv looks like when you open it: a few rows, some already answered.
    with open(review.review_file(), newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    sample = rows[:12]
    sample[0]["category"], sample[2]["category"], sample[3]["category"] = "y", "Social", "Food"
    OUT.mkdir(exist_ok=True)
    with open(OUT / "review.csv", "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, review.FIELDS)
        writer.writeheader()
        writer.writerows(sample)
    # Then answer everything the way a user would (y = take the suggestion), leaving a few open.
    for row in rows:
        if row["suggested"]:
            row["category"] = "y"
        elif row["description"] in ("KOWALSKI HARDWARE", "CITY BIKE CO", "CORNER BAKERY CAFE"):
            row["category"] = "Misc" if row["description"] != "CORNER BAKERY CAFE" else "Food"
    with open(review.review_file(), "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, review.FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    review.apply()
    con = db.connect()
    report_text = report.build(con, "2026-11")
    con.close()
    for name in ("transactions.csv", "Finances_view.xlsx"):
        shutil.copy(WORK / "exports" / name, OUT / name)
    (OUT / "report.txt").write_text(report_text + "\n", encoding="utf-8")
    shutil.rmtree(WORK, ignore_errors=True)
    print(f"Wrote sample files to {OUT}")


if __name__ == "__main__":
    main()
