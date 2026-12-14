"""Entries the bank never sees: cash, and purchases paid from a Venmo balance.

Stored in the database with source='manual', in their own accounts. Sync and replay only touch
SimpleFIN accounts, so these are never overwritten.
"""
import time
import uuid
from datetime import date, datetime

from . import categorize, db, export
from .conventions import txn_date

ACCOUNTS = {"cash": ("manual-cash", "Cash"), "venmo": ("manual-venmo", "Venmo balance")}


def add(amount: str, description: str, paid: str = "cash", category: str | None = None,
        day: date | None = None) -> None:
    """`amount` uses the spreadsheet's sign: spending positive, a refund negative."""
    if paid not in ACCOUNTS:
        raise SystemExit(f"Paid with must be one of: {', '.join(ACCOUNTS)}")
    try:
        cents = -db.cents(amount)
    except ArithmeticError:
        raise SystemExit(f"'{amount}' is not an amount.")
    if cents == 0:
        raise SystemExit("Amount can't be zero.")
    if category:
        names = {c["name"].lower(): c["name"] for c in categorize.read_rules("categories.csv")}
        if category.lower() not in names:
            raise SystemExit(f"Unknown category '{category}'. Categories: {', '.join(names.values())}")
        category = names[category.lower()]
    day = day or date.today()
    when = int(datetime(day.year, day.month, day.day, 12).timestamp())
    account_id, account_name = ACCOUNTS[paid]
    txn_id = "M-" + uuid.uuid4().hex[:8]
    con = db.connect()
    now = int(time.time())
    con.execute("INSERT OR IGNORE INTO accounts (id, name, org, source, kind, include, "
                "counts_as_spending, first_seen, last_seen) VALUES (?, ?, 'Manual', 'manual', ?, 1, 1, ?, ?)",
                (account_id, account_name, paid, now, now))
    con.execute("INSERT INTO transactions (account_id, id, posted, transacted_at, amount_cents, "
                "description, category, category_source, source, first_seen, last_seen) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'manual', ?, ?)",
                (account_id, txn_id, when, when, cents, description, category,
                 categorize.USER if category else None, now, now))
    categorize.apply(con)
    export.run(con)
    con.commit()
    con.close()
    print(f"Added {txn_id}: {day} {account_name} {-cents / 100:,.2f} {description}"
          f" [{category or 'needs a category: run review'}]")


def listing() -> None:
    con = db.connect()
    rows = con.execute(
        "SELECT t.id, t.posted, t.transacted_at, t.amount_cents, a.name, t.description, t.category "
        "FROM transactions t JOIN accounts a ON a.id = t.account_id WHERE t.source = 'manual' "
        "ORDER BY COALESCE(t.transacted_at, t.posted) DESC").fetchall()
    con.close()
    if not rows:
        print("No manual entries. Add one: python simplefin_sync.py add <amount> <description>")
    for txn_id, posted, at, cents, account, description, category in rows:
        print(f"{txn_id}  {txn_date(posted, at)}  {-cents / 100:>9,.2f}  {account:<13} "
              f"{category or '(no category)':<16} {description}")


def remove(txn_id: str) -> None:
    con = db.connect()
    deleted = con.execute("DELETE FROM transactions WHERE source = 'manual' AND id = ?", (txn_id,)).rowcount
    if not deleted:
        con.close()
        raise SystemExit(f"No manual entry {txn_id}. List them: python simplefin_sync.py manual")
    export.run(con)
    con.commit()
    con.close()
    print(f"Removed {txn_id}.")
