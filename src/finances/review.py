"""Fill in missing categories through a CSV file that opens in Excel."""
import csv
import hashlib

from . import categorize, config, db
from . import export as transactions_export
from .conventions import spend_cents, txn_date

FIELDS = ["date", "amount", "account", "description", "suggested", "category", "key"]


def review_file():
    return config.EXPORT_DIR / "review.csv"


def _key(account_id: str, txn_id: str) -> str:
    return "k" + hashlib.sha1(f"{account_id}\0{txn_id}".encode()).hexdigest()[:12]


def _pending(con) -> dict:
    rows = con.execute(
        "SELECT t.account_id, t.id, t.posted, t.transacted_at, t.amount_cents, a.name, "
        "t.description, t.suggested_category FROM transactions t "
        "JOIN accounts a ON a.id = t.account_id "
        "WHERE t.category IS NULL AND a.counts_as_spending = 1 "
        "ORDER BY COALESCE(t.transacted_at, t.posted) DESC").fetchall()
    return {_key(r[0], r[1]): r for r in rows}


def _read() -> list[dict]:
    raw = review_file().read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")  # Excel's plain "CSV" format
    return list(csv.DictReader(text.splitlines()))


def export() -> None:
    con = db.connect()
    pending = _pending(con)
    con.close()
    if review_file().exists() and any(
            (r.get("category") or "").strip() and r.get("key") in pending for r in _read()):
        raise SystemExit(f"{review_file()} has answers not saved yet. "
                         "Run: python simplefin_sync.py review apply")
    config.EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    with open(review_file(), "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(FIELDS)
        for key, (_, _, posted, at, cents, account, description, suggested) in pending.items():
            writer.writerow([txn_date(posted, at).isoformat(), f"{spend_cents(cents) / 100:.2f}",
                             account, description, suggested or "", "", key])
    print(f"{len(pending)} transactions need a category: {review_file()}")
    print("Fill in the category column (y = accept the suggestion), save, then run: review apply")


def apply() -> None:
    """All answers are checked before any is saved."""
    names = {c["name"].lower(): c["name"] for c in categorize.read_rules("categories.csv")}
    con = db.connect()
    pending = _pending(con)
    answers, errors = [], []
    for line, row in enumerate(_read(), 2):
        answer = (row.get("category") or "").strip()
        if not answer or row.get("key") not in pending:
            continue
        if answer.lower() == "y":
            answer = (row.get("suggested") or "").strip()
        if answer.lower() not in names:
            errors.append(f"row {line}: unknown category '{row['category']}'")
            continue
        account_id, txn_id = pending[row["key"]][:2]
        answers.append((account_id, txn_id, names[answer.lower()]))
    if errors:
        con.close()
        raise SystemExit("Nothing saved.\n" + "\n".join(errors)
                         + f"\nCategories: {', '.join(names.values())}")
    for answer in answers:
        categorize.save_correction(*answer)
    categorize.apply(con)
    transactions_export.run(con)
    con.close()
    print(f"Saved {len(answers)} categories; {len(pending) - len(answers)} still need one.")
