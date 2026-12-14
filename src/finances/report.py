"""Monthly spending report: budget groups, change from the previous month, top merchants."""
import re
from collections import defaultdict

from . import categorize, daily, db, notify
from .conventions import budget_month, spend_cents

TOP_MERCHANTS = 10
_PREFIX = re.compile(r"^(SQ|TST|PY|PAYPAL|SP|PP)\s*\*\s*", re.IGNORECASE)


def merchant(description: str) -> str:
    """Collapse 'SQ *COLECTIVO WILLY ST' and 'CULVERS #12' style names so repeats add up."""
    name = _PREFIX.sub("", (description or "").strip().upper())
    name = re.sub(r"[#*]\s*\d+.*$", "", name)
    name = re.sub(r"\s+\d[\d-]*$", "", name)
    return " ".join(name.split()[:3]) or "(none)"


def month_before(month: str) -> str:
    year, number = map(int, month.split("-"))
    return f"{year - 1}-12" if number == 1 else f"{year}-{number - 1:02d}"


def load(con) -> list[dict]:
    """Rows that count toward totals: spending and income categories in spending accounts."""
    cats = {c["name"]: c for c in categorize.read_rules("categories.csv")}
    out = []
    for posted, at, moved, cents, description, category in con.execute(
            "SELECT t.posted, t.transacted_at, t.budget_month, t.amount_cents, t.description, t.category "
            "FROM transactions t JOIN accounts a ON a.id = t.account_id "
            "WHERE a.include = 1 AND a.counts_as_spending = 1"):
        cat = cats.get(category)
        if category is not None and (cat is None or cat["kind"] == "excluded"):
            continue
        out.append({"month": budget_month(posted, at, moved), "cents": spend_cents(cents),
                    "description": description, "category": category,
                    "kind": cat["kind"] if cat else None,
                    "group": (cat["budget_group"] or cat["name"]) if cat else None})
    return out


def money(cents: int) -> str:
    return f"{cents / 100:,.2f}"


def signed(cents: int) -> str:
    return f"{cents / 100:+,.2f}"


def build(con, month: str | None = None) -> str:
    rows = load(con)
    if not rows:
        return "No transactions."
    month = month or max(r["month"] for r in rows)
    prev = month_before(month)
    cats = categorize.read_rules("categories.csv")
    totals = defaultdict(int)  # (month, category) -> cents
    for r in rows:
        if r["kind"] == "spending":
            totals[r["month"], r["category"]] += r["cents"]
    lines = [f"Spending for {month} (change vs {prev})", ""]
    groups = [c["name"] for c in cats if c["kind"] == "spending" and not c["parent"]
              and c["budget_group"] == c["name"]]
    grand = grand_prev = 0
    for group in groups:
        members = [c for c in cats if c["kind"] == "spending" and (c["budget_group"] or c["name"]) == group]
        now = sum(totals[month, c["name"]] for c in members)
        before = sum(totals[prev, c["name"]] for c in members)
        grand, grand_prev = grand + now, grand_prev + before
        top = next(c for c in members if c["name"] == group)
        target = round(float(top["monthly_target"]) * 100) if top["monthly_target"] else None
        goal = (f"  of {money(target)}  ({'over' if now > target else 'under'} by "
                f"{money(abs(now - target))})") if target else ""
        lines.append(f"{group:<18}{money(now):>11}{signed(now - before):>12}{goal}")
        for c in members:
            n, b = totals[month, c["name"]], totals[prev, c["name"]]
            if (n or b) and len(members) > 1:
                lines.append(f"  {c['name']:<16}{money(n):>11}{signed(n - b):>12}")
    lines += ["-" * 41, f"{'Total spending':<18}{money(grand):>11}{signed(grand - grand_prev):>12}", ""]

    income = sum(-r["cents"] for r in rows if r["month"] == month and r["kind"] == "income")
    income_prev = sum(-r["cents"] for r in rows if r["month"] == prev and r["kind"] == "income")
    lines.append(f"{'Income':<18}{money(income):>11}{signed(income - income_prev):>12}")
    lines.append(f"{'Left over':<18}{money(income - grand):>11}")

    pending = [r for r in rows if r["month"] == month and r["category"] is None]
    if pending:
        lines += ["", f"Not counted: {len(pending)} uncategorized transactions, "
                      f"{money(sum(r['cents'] for r in pending))}. Run: review"]

    merchants = defaultdict(int)
    for r in rows:
        if r["month"] == month and r["kind"] == "spending":
            merchants[merchant(r["description"])] += r["cents"]
    lines += ["", "Top merchants"]
    for name, cents in sorted(merchants.items(), key=lambda m: -m[1])[:TOP_MERCHANTS]:
        lines.append(f"  {name:<30}{money(cents):>11}")
    hours = daily.last_ok_hours(con)
    if hours is None or hours > daily.STALE_HOURS or notify.current_alert():
        lines += ["", "WARNING: bank data may be out of date. Run: status"]
    return "\n".join(lines)


def run(month: str | None = None) -> None:
    con = db.connect()
    try:
        print(build(con, month))
    finally:
        con.close()
