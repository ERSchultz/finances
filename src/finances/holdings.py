"""Investment positions from the latest holdings snapshot: per account, and allocation overall."""
from collections import defaultdict

from . import db

MISMATCH_CENTS = 100  # holdings are rounded; flag a gap over $1


def latest(con) -> list[tuple]:
    """(account name, org, symbol, description, shares, value_cents, day) from each account's newest snapshot."""
    return con.execute(
        "SELECT a.name, a.org, h.symbol, h.description, h.shares, h.market_value_cents, h.day "
        "FROM holdings_history h JOIN accounts a ON a.id = h.account_id "
        "WHERE h.day = (SELECT MAX(day) FROM holdings_history WHERE account_id = h.account_id) "
        "ORDER BY a.org, a.name, h.market_value_cents DESC").fetchall()


def balances(con) -> dict:
    """account name -> stored balance in cents."""
    return {name: cents for name, cents in con.execute(
        "SELECT name, balance_cents FROM accounts WHERE balance_cents IS NOT NULL")}


def money(cents: int) -> str:
    return f"{cents / 100:,.2f}"


def build(con) -> str:
    rows = latest(con)
    balance = balances(con)
    if not rows:
        return "No holdings yet. Run: sync"
    by_account = defaultdict(list)
    overall = defaultdict(int)
    for name, org, symbol, description, shares, value, day in rows:
        value = value or 0
        by_account[name, org, day].append((symbol or description or "(unknown)", shares, value))
        overall[symbol or description or "(unknown)"] += value
    grand = sum(overall.values())
    suspect = False
    lines = [f"Holdings as of {max(k[2] for k in by_account)}", ""]
    for (name, org, day), positions in by_account.items():
        total = sum(v for _, _, v in positions)
        lines.append(f"{org} {name}  {money(total)}" + ("" if day == max(k[2] for k in by_account)
                                                         else f"  (last seen {day})"))
        for symbol, shares, value in positions:
            pct = f"{100 * value / total:5.1f}%" if total else "     -"
            lines.append(f"  {symbol[:16]:<16}{(shares or ''):>12}{money(value):>14}{pct:>8}")
        gap = balance.get(name, total) - total
        if abs(gap) > MISMATCH_CENTS:
            suspect = True
            lines.append(f"  ! Account balance is {money(balance[name])}; {money(gap)} is not "
                         f"covered by these positions, so their values look wrong")
    lines += ["", "Allocation across all accounts" + (
        " (UNRELIABLE: some account values above do not match the balance)" if suspect else "")]
    for symbol, value in sorted(overall.items(), key=lambda kv: -kv[1]):
        pct = 100 * value / grand if grand else 0
        lines.append(f"  {symbol[:16]:<16}{money(value):>14}{pct:>7.1f}%")
    lines.append(f"  {'Total':<16}{money(grand):>14}")
    lines += ["", "Cost basis is not supplied by the banks, so there is no gain/loss."]
    return "\n".join(lines)


def run() -> None:
    con = db.connect()
    try:
        print(build(con))
    finally:
        con.close()
