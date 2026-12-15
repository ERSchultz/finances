"""Write exports/transactions.csv and exports/Finances_view.xlsx (read-only views for Excel)."""
import csv

from . import categorize, config, db, networth
from .conventions import budget_month, spend_cents, txn_date

FIELDS = ["date", "month", "amount", "account", "description", "category", "parent", "group",
          "kind", "counts_as_spending", "id"]


def transactions_file():
    return config.EXPORT_DIR / "transactions.csv"


def records(con) -> list[list]:
    """Every transaction from included accounts, newest first, one value per FIELDS column.

    The date is a real date; everything else is already in its final form.
    """
    cats = {c["name"]: c for c in categorize.read_rules("categories.csv")}
    rows = con.execute(
        "SELECT t.account_id, t.id, t.posted, t.transacted_at, t.amount_cents, a.name, "
        "t.description, t.category, a.counts_as_spending, t.budget_month FROM transactions t "
        "JOIN accounts a ON a.id = t.account_id WHERE a.include = 1").fetchall()
    rows.sort(key=lambda r: txn_date(r[2], r[3]), reverse=True)
    out = []
    for account_id, txn_id, posted, at, cents, account, description, category, counts, moved in rows:
        cat = cats.get(category, {})
        out.append([txn_date(posted, at), budget_month(posted, at, moved), spend_cents(cents) / 100,
                    account, description, category or "Uncategorized", cat.get("parent", ""),
                    cat.get("budget_group", ""), cat.get("kind", ""), int(bool(counts)),
                    f"{account_id}/{txn_id}"])
    return out


def run(con=None) -> int:
    """Refresh both files. Returns the row count."""
    own = con is None
    con = con or db.connect()
    rows = records(con)
    from . import workbook
    last_ok = con.execute("SELECT MAX(finished_at) FROM sync_runs WHERE outcome = 'ok'").fetchone()[0]
    balances = (networth.accounts_now(con), networth.history(con))
    if own:
        con.close()
    config.EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    with open(transactions_file(), "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(FIELDS)
        for r in rows:
            writer.writerow([r[0].isoformat(), r[1], f"{r[2]:.2f}", *r[3:]])
    try:
        workbook.write(rows, last_ok, balances)
    except PermissionError:  # open in Excel; the next refresh will catch up
        print(f"{workbook.workbook_file()} is open in Excel, so it was not refreshed.")
    return len(rows)
