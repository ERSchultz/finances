"""Investment positions from the latest holdings snapshot: per account, and allocation overall.

Accounts flagged own_prices (set-account --own-prices) are valued with our own quotes, because
the bank's values are unreliable; the rest of the balance is shown as Cash. Other accounts use
the bank's values, and a gap against the account balance is flagged.
"""
from collections import defaultdict

from . import db, quotes

MISMATCH_CENTS = 100       # bank-priced: holdings are rounded; flag a gap over $1
OVERDRAWN_FRACTION = 0.02  # own-priced: flag positions worth more than the balance by over 2%


def latest(con) -> list[tuple]:
    """(name, org, symbol, description, shares, value_cents, day, own_prices, quote_date)
    from each account's newest snapshot. value_cents is None for an own-priced, unpriced position."""
    return con.execute(
        "SELECT a.name, a.org, h.symbol, h.description, h.shares, "
        "CASE WHEN a.own_prices = 1 THEN h.value_cents ELSE h.market_value_cents END, "
        "h.day, COALESCE(a.own_prices, 0), h.quote_date "
        "FROM holdings_history h JOIN accounts a ON a.id = h.account_id "
        "WHERE h.day = (SELECT MAX(day) FROM holdings_history WHERE account_id = h.account_id) "
        "ORDER BY a.org, a.name, 6 DESC").fetchall()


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
    accounts = defaultdict(list)
    for name, org, symbol, description, shares, value, day, own, qdate in rows:
        accounts[name, org, day, own].append((symbol or description or "(unknown)", shares, value, qdate))
    newest = max(k[2] for k in accounts)
    overall, suspect = defaultdict(int), False
    lines = [f"Holdings as of {newest}", ""]
    for (name, org, day, own), positions in accounts.items():
        priced = sum(v for _, _, v, _ in positions if v is not None)
        unpriced = [p for p in positions if p[2] is None]
        bal = balance.get(name)
        denom = bal if own and bal else priced
        dates = sorted({q for *_, q in positions if q})
        note = (f"  (quotes as of {dates[-1]})" if own and dates else "") + (
            "" if day == newest else f"  (last seen {day})")
        lines.append(f"{org} {name}  {money(bal if own and bal is not None else priced)}{note}")
        for symbol, shares, value, _ in positions:
            if value is None:
                lines.append(f"  {symbol[:16]:<16}{(shares or ''):>12}{'no price':>14}")
                continue
            pct = f"{100 * value / denom:5.1f}%" if denom else "     -"
            lines.append(f"  {symbol[:16]:<16}{(shares or ''):>12}{money(value):>14}{pct:>8}")
            overall[symbol] += value
        if own and bal is not None and not unpriced:
            cash = bal - priced
            if cash < -OVERDRAWN_FRACTION * bal:
                lines.append(f"  ! Positions are worth {money(-cash)} more than the balance; "
                             f"check the quotes")
            else:
                lines.append(f"  {'Cash (balance - positions)':<28}{money(cash):>10}"
                             f"{100 * cash / bal:>8.1f}%")
                overall["Cash"] += cash
        elif own and unpriced:
            lines.append(f"  ! {len(unpriced)} position(s) have no price, so cash is not computed. "
                         f"Run: holdings --refresh")
        elif not own and bal is not None and abs(bal - priced) > MISMATCH_CENTS:
            suspect = True
            lines.append(f"  ! Account balance is {money(bal)}; {money(bal - priced)} is not "
                         f"covered by these positions, so their values look wrong")
    grand = sum(overall.values())
    lines += ["", "Allocation across all accounts" + (
        " (UNRELIABLE: some bank-priced values above do not match the balance)" if suspect else "")]
    for symbol, value in sorted(overall.items(), key=lambda kv: -kv[1]):
        pct = 100 * value / grand if grand else 0
        lines.append(f"  {symbol[:16]:<16}{money(value):>14}{pct:>7.1f}%")
    lines.append(f"  {'Total':<16}{money(grand):>14}")
    lines += ["", "Cost basis is not supplied by the banks, so there is no gain/loss."]
    return "\n".join(lines)


def run(refresh: bool = False) -> None:
    con = db.connect()
    try:
        if refresh:
            quotes.apply(con, force=True)
        print(build(con))
    finally:
        con.close()
