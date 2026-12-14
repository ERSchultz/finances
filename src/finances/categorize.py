"""Assign categories from rules. Never overrides a category set by the user."""
import csv
import re

from . import config, db

AUTO = "rule"  # transactions.category_source for anything assigned here
USER = "user"
MERCHANT_KINDS = ("checking", "credit")


def read_rules(name: str) -> list[dict]:
    with open(config.RULES_DIR / name, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def load_transfer_rules() -> list[dict]:
    return [{**r, "regex": re.compile(r["pattern"], re.IGNORECASE),
             "kinds": r["account_kinds"].split("|")} for r in read_rules("transfers.csv")]


def load_merchant_rules() -> list[dict]:
    always = {c["name"] for c in read_rules("categories.csv") if c["always_review"] == "yes"}
    return [{**r, "regex": re.compile(r["pattern"], re.IGNORECASE), "kinds": MERCHANT_KINDS,
             "review": r["review"] == "yes" or r["category"] in always}
            for r in read_rules("merchants.csv")]


def find(rules: list[dict], kind: str, amount_cents: int, description: str) -> dict | None:
    """First rule that fits. Order in the CSV matters."""
    direction = "in" if amount_cents > 0 else "out"
    for rule in rules:
        if (kind in rule["kinds"] and rule["direction"] in (direction, "any")
                and rule["regex"].search(description or "")):
            return rule
    return None


def match(rules: list[dict], kind: str, amount_cents: int, description: str) -> str | None:
    rule = find(rules, kind, amount_cents, description)
    return rule["category"] if rule else None


def corrections_file():
    # Kept outside the database so a rebuilt database (replay) gets the user's choices back.
    return config.DATA_DIR / "corrections.csv"


def save_correction(account_id: str, txn_id: str, category: str) -> None:
    path = corrections_file()
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if new:
            writer.writerow(["account_id", "id", "category"])
        writer.writerow([account_id, txn_id, category])


def apply(con) -> int:
    """User corrections first, then rules over everything else. Returns rows matched by rules."""
    if corrections_file().exists():
        with open(corrections_file(), newline="", encoding="utf-8") as f:
            for c in csv.DictReader(f):  # later lines win
                con.execute("UPDATE transactions SET category=?, category_source=?, "
                            "suggested_category=NULL WHERE account_id=? AND id=?",
                            (c["category"], USER, c["account_id"], c["id"]))
    transfers, merchants = load_transfer_rules(), load_merchant_rules()
    rows = con.execute(
        "SELECT t.account_id, t.id, a.kind, t.amount_cents, t.description "
        "FROM transactions t JOIN accounts a ON a.id = t.account_id "
        "WHERE t.category IS NULL OR t.category_source = ?", (AUTO,)).fetchall()
    matched = 0
    for account_id, txn_id, kind, amount, description in rows:
        rule = (find(transfers, kind, amount, description)
                or find(merchants, kind, amount, description))
        category = suggested = None
        if rule and rule.get("review"):
            suggested = rule["category"]
        elif rule:
            category = rule["category"]
            matched += 1
        con.execute("UPDATE transactions SET category=?, category_source=?, suggested_category=? "
                    "WHERE account_id=? AND id=?",
                    (category, AUTO if category else None, suggested, account_id, txn_id))
    con.commit()
    return matched


def run() -> None:
    con = db.connect()
    matched = apply(con)
    summary = con.execute(
        "SELECT category, COUNT(*), SUM(ABS(amount_cents)) FROM transactions "
        "WHERE category IS NOT NULL GROUP BY category ORDER BY category").fetchall()
    con.close()
    print(f"Rules matched {matched} transactions.")
    for category, count, total in summary:
        print(f"  {category:14} {count:4}  {total / 100:12,.2f}")
