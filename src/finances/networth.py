"""Net worth report from balance_history: balances by account type, change over time."""
from datetime import date, timedelta

from . import db

# account kind -> section; a missing or unrecognized kind falls into "Other"
SECTIONS = (("Cash", ("checking", "savings")), ("Investments", ("investment",)),
            ("Debts", ("credit", "loan")), ("Other", ()))
DEFAULT_DAYS = 30
STALE_DAYS = 3


def section(kind: str | None) -> str:
    return next((name for name, kinds in SECTIONS if kind in kinds), "Other")


def money(cents: int) -> str:
    return f"{cents / 100:,.2f}"


def signed(cents: int) -> str:
    return f"{cents / 100:+,.2f}"


def _balances(con, as_of: str) -> dict:
    """account id -> (name, org, kind, day, cents): each account's latest snapshot on or before as_of."""
    return {row[0]: row[1:] for row in con.execute(
        "SELECT h.account_id, a.name, a.org, a.kind, h.day, h.balance_cents "
        "FROM balance_history h JOIN accounts a ON a.id = h.account_id "
        "WHERE h.day = (SELECT MAX(day) FROM balance_history "
        "               WHERE account_id = h.account_id AND day <= ?)", (as_of,))}


def history(con) -> list[tuple]:
    """(day, {section: cents}, total) for every day with a snapshot, oldest first.

    Each day uses every account's latest snapshot up to that day, so an account missed
    by one sync keeps its last known balance instead of dropping out of the total.
    """
    out = []
    for (day,) in con.execute("SELECT DISTINCT day FROM balance_history ORDER BY day").fetchall():
        sections = {name: 0 for name, _ in SECTIONS}
        for _, _, kind, _, cents in _balances(con, day).values():
            sections[section(kind)] += cents
        out.append((day, sections, sum(sections.values())))
    return out


def accounts_now(con) -> list[tuple]:
    """(section, org, name, day, cents) for each account's latest snapshot, in report order."""
    latest = con.execute("SELECT MAX(day) FROM balance_history").fetchone()[0]
    if latest is None:
        return []
    rows = [(section(kind), org, name, day, cents)
            for name, org, kind, day, cents in _balances(con, latest).values()]
    order = [name for name, _ in SECTIONS]
    return sorted(rows, key=lambda r: (order.index(r[0]), -r[4]))


def build(con, days: int = DEFAULT_DAYS) -> str:
    latest_day = con.execute("SELECT MAX(day) FROM balance_history").fetchone()[0]
    if latest_day is None:
        return "No balances yet. Run: sync"
    now = _balances(con, latest_day)
    then_day = (date.fromisoformat(latest_day) - timedelta(days=days)).isoformat()
    then = _balances(con, then_day)

    lines = [f"Net worth as of {latest_day}", ""]
    for title, _ in SECTIONS:
        members = sorted((v for v in now.values() if section(v[2]) == title), key=lambda v: -v[4])
        if not members:
            continue
        lines.append(f"{title:<14}{money(sum(v[4] for v in members)):>14}")
        for name, org, _, day, cents in members:
            stale = f"  (last seen {day})" if day < (
                date.fromisoformat(latest_day) - timedelta(days=STALE_DAYS)).isoformat() else ""
            lines.append(f"  {(org or '')[:12]:<12} {(name or '')[:24]:<24}{money(cents):>12}{stale}")
    total = sum(v[4] for v in now.values())
    lines += ["-" * 44, f"{'Net worth':<14}{money(total):>14}", ""]

    if then:
        # Compare only accounts present at both dates so a newly linked account is not "growth".
        shared = now.keys() & then.keys()
        change = sum(now[a][4] - then[a][4] for a in shared)
        first_day = min(v[3] for v in then.values())
        note = "" if len(shared) == len(now) else f" ({len(now) - len(shared)} newer accounts left out)"
        lines.append(f"Change since {first_day}: {signed(change)}{note}")
    else:
        first = con.execute("SELECT MIN(day) FROM balance_history").fetchone()[0]
        lines.append(f"No snapshot from {days} days ago yet; history starts {first}.")
    return "\n".join(lines)


def run(days: int = DEFAULT_DAYS) -> None:
    con = db.connect()
    try:
        print(build(con, days))
    finally:
        con.close()
