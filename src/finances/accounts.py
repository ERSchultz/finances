"""Per-account settings."""
from . import db

KINDS = ("checking", "savings", "credit", "loan", "investment", "other")
SPENDING_KINDS = ("checking", "credit")  # default for "counts as spending"

ORDER = "ORDER BY org, name, id"


def show() -> None:
    con = db.connect()
    rows = con.execute(
        f"SELECT org, name, balance_cents, kind, include, counts_as_spending, own_prices FROM accounts {ORDER}"
    ).fetchall()
    con.close()
    if not rows:
        print("No accounts yet. Run: python simplefin_sync.py discover")
        return
    for number, (org, name, balance, kind, include, spending, own_prices) in enumerate(rows, 1):
        if kind is None:
            status = "NOT REVIEWED"
        elif not include:
            status = f"{kind}, excluded"
        else:
            status = f"{kind}, {'counts' if spending else 'does not count'} as spending"
        priced = ", own prices" if own_prices else ""
        print(f"{number:>3}. {org or '?'} | {name} | {(balance or 0) / 100:,.2f} | {status}{priced}")


def configure(number: int, kind: str, include: bool = True, spending: bool | None = None,
              own_prices: bool | None = None) -> None:
    if kind not in KINDS:
        raise SystemExit(f"Kind must be one of: {', '.join(KINDS)}")
    con = db.connect()
    ids = [r[0] for r in con.execute(f"SELECT id FROM accounts {ORDER}")]
    if not 1 <= number <= len(ids):
        raise SystemExit(f"No account #{number}. Run: python simplefin_sync.py accounts")
    if spending is None:
        spending = kind in SPENDING_KINDS
    con.execute("UPDATE accounts SET kind=?, include=?, counts_as_spending=? WHERE id=?",
                (kind, int(include), int(include and spending), ids[number - 1]))
    if own_prices is not None:  # left alone unless asked
        con.execute("UPDATE accounts SET own_prices=? WHERE id=?", (int(own_prices), ids[number - 1]))
    con.commit()
    con.close()
    show()
