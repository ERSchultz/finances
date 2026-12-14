"""Count a transaction in a different budget month. The real date never changes."""
import re
from datetime import date

from . import db, export
from .conventions import budget_month, spend_cents, txn_date
from .review import _key

MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
KEY = re.compile(r"^k[0-9a-f]{12}$")


def run(month: str, words: list[str], day: date | None = None, everything: bool = False) -> None:
    """`month` is YYYY-MM, or 'clear' to count the transaction in its own month again.

    `words` match the description (any case), or are one key shown by an earlier listing.
    """
    if month != "clear" and not MONTH.match(month):
        raise SystemExit(f"Month must look like 2026-12, or 'clear'. Got '{month}'.")
    text = " ".join(words).lower()
    con = db.connect()
    found = []
    for account_id, txn_id, posted, at, cents, name, description, moved in con.execute(
            "SELECT t.account_id, t.id, t.posted, t.transacted_at, t.amount_cents, a.name, "
            "t.description, t.budget_month FROM transactions t "
            "JOIN accounts a ON a.id = t.account_id WHERE a.include = 1"):
        key = _key(account_id, txn_id)
        if (key == text if KEY.match(text) else text in (description or "").lower()) and (
                day is None or txn_date(posted, at) == day):
            found.append((txn_date(posted, at), key, account_id, txn_id, cents, name, description,
                          budget_month(posted, at, moved)))
    found.sort(reverse=True)
    if not text or not found:
        con.close()
        raise SystemExit(f"No transaction matches '{text}'." if text else "Say what to move.")
    if len(found) > 1 and not everything:
        con.close()
        lines = [f"  {key}  {d}  {spend_cents(cents) / 100:>9,.2f}  {name[:22]:<22} {description[:40]}"
                 f"  [counts in {counted}]" for d, key, _, _, cents, name, description, counted in found]
        raise SystemExit(f"{len(found)} transactions match; nothing moved. Repeat with a key, "
                         "--date YYYY-MM-DD, or --all:\n" + "\n".join(lines))
    for d, key, account_id, txn_id, cents, name, description, _ in found:
        con.execute("UPDATE transactions SET budget_month = ? WHERE account_id = ? AND id = ?",
                    (None if month == "clear" else month, account_id, txn_id))
        print(f"{d}  {spend_cents(cents) / 100:>9,.2f}  {description[:40]} -> "
              f"{'its own month' if month == 'clear' else month}")
    export.run(con)
    con.commit()
    con.close()
