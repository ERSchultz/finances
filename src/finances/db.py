"""SQLite schema and writes."""
import json
import sqlite3
import time
from decimal import Decimal

from . import config

# Applied in order; PRAGMA user_version records how many have run. Never edit a
# released migration, only append.
MIGRATIONS = [
    # 1: original tables (IF NOT EXISTS so a pre-versioning database upgrades cleanly)
    """
    CREATE TABLE IF NOT EXISTS accounts (
        id TEXT PRIMARY KEY, name TEXT, org TEXT, currency TEXT,
        balance_cents INTEGER, balance_date INTEGER);
    CREATE TABLE IF NOT EXISTS transactions (
        account_id TEXT, id TEXT, posted INTEGER, amount_cents INTEGER,
        description TEXT, payee TEXT, memo TEXT, category TEXT,
        PRIMARY KEY (account_id, id));
    """,
    # 2: provenance
    """
    ALTER TABLE accounts ADD COLUMN source TEXT NOT NULL DEFAULT 'simplefin';
    ALTER TABLE accounts ADD COLUMN first_seen INTEGER;
    ALTER TABLE accounts ADD COLUMN last_seen INTEGER;
    ALTER TABLE transactions ADD COLUMN source TEXT NOT NULL DEFAULT 'simplefin';
    ALTER TABLE transactions ADD COLUMN first_seen INTEGER;
    ALTER TABLE transactions ADD COLUMN last_seen INTEGER;
    """,
    # 3: purchase date, available balance, bank connections, extra
    """
    ALTER TABLE accounts ADD COLUMN available_balance_cents INTEGER;
    ALTER TABLE accounts ADD COLUMN conn_id TEXT;
    ALTER TABLE accounts ADD COLUMN extra TEXT;
    ALTER TABLE transactions ADD COLUMN transacted_at INTEGER;
    ALTER TABLE transactions ADD COLUMN extra TEXT;
    CREATE TABLE connections (
        conn_id TEXT PRIMARY KEY, name TEXT, org_id TEXT, org_url TEXT, sfin_url TEXT,
        first_seen INTEGER, last_seen INTEGER);
    """,
    # 4: sync log
    """
    CREATE TABLE sync_runs (
        id INTEGER PRIMARY KEY, command TEXT, started_at INTEGER, finished_at INTEGER,
        window_start INTEGER, window_end INTEGER, request_count INTEGER NOT NULL DEFAULT 0,
        accounts INTEGER NOT NULL DEFAULT 0, new INTEGER NOT NULL DEFAULT 0,
        updated INTEGER NOT NULL DEFAULT 0, messages TEXT NOT NULL DEFAULT '',
        outcome TEXT NOT NULL DEFAULT 'running');
    """,
    # 5: per-account settings chosen by the user (NULL = not reviewed yet)
    """
    ALTER TABLE accounts ADD COLUMN kind TEXT;
    ALTER TABLE accounts ADD COLUMN include INTEGER;
    ALTER TABLE accounts ADD COLUMN counts_as_spending INTEGER;
    """,
    # 6: who set the category ('rule', or NULL/'user' which rules never touch)
    """
    ALTER TABLE transactions ADD COLUMN category_source TEXT;
    """,
    # 7: a rule's guess awaiting review
    """
    ALTER TABLE transactions ADD COLUMN suggested_category TEXT;
    """,
    # 8: count a purchase in another month than its date (YYYY-MM); NULL = its own month
    """
    ALTER TABLE transactions ADD COLUMN budget_month TEXT;
    """,
    # 9: one balance per account per local day, for net worth over time. The first
    # row is backfilled from the latest balances already stored.
    """
    CREATE TABLE balance_history (
        account_id TEXT NOT NULL, day TEXT NOT NULL, balance_cents INTEGER NOT NULL,
        available_balance_cents INTEGER, balance_date INTEGER, seen_at INTEGER,
        PRIMARY KEY (account_id, day));
    INSERT INTO balance_history
        SELECT id, date(COALESCE(last_seen, balance_date), 'unixepoch', 'localtime'),
               balance_cents, available_balance_cents, balance_date, last_seen
        FROM accounts WHERE balance_cents IS NOT NULL
                        AND COALESCE(last_seen, balance_date) IS NOT NULL;
    """,
    # 10: positions held in investment accounts, one snapshot per account per local day.
    # shares is exact decimal text; cost basis is NULL when the bank does not supply it.
    """
    CREATE TABLE holdings_history (
        account_id TEXT NOT NULL, day TEXT NOT NULL, symbol TEXT NOT NULL DEFAULT '',
        description TEXT NOT NULL DEFAULT '', shares TEXT, market_value_cents INTEGER,
        cost_basis_cents INTEGER, seen_at INTEGER,
        PRIMARY KEY (account_id, day, symbol, description));
    """,
    # 11: our own valuation of positions where the bank's values are unreliable. quote_price
    # is exact decimal text; quote_fetched is the local day we asked; value_cents is shares x price.
    """
    ALTER TABLE accounts ADD COLUMN own_prices INTEGER;
    ALTER TABLE holdings_history ADD COLUMN quote_price TEXT;
    ALTER TABLE holdings_history ADD COLUMN quote_date TEXT;
    ALTER TABLE holdings_history ADD COLUMN quote_fetched TEXT;
    ALTER TABLE holdings_history ADD COLUMN value_cents INTEGER;
    """,
]


def connect() -> sqlite3.Connection:
    config.DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(config.DB_FILE)
    migrate(con)
    return con


def migrate(con: sqlite3.Connection) -> None:
    version = con.execute("PRAGMA user_version").fetchone()[0]
    if version > len(MIGRATIONS):
        raise SystemExit(f"Database is version {version}, newer than this code. Update the code.")
    for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
        try:
            con.executescript(f"BEGIN;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;")
        except sqlite3.Error:
            con.rollback()
            raise


def cents(amount: str) -> int:
    return int((Decimal(amount) * 100).quantize(Decimal(1)))


def upsert(con: sqlite3.Connection, table: str, keys: tuple, row: dict, seen_at: int) -> bool:
    """Insert or update. Columns not in `row` (category, user settings) are never touched.

    Returns True if the row is new.
    """
    where = " AND ".join(f"{k}=?" for k in keys)
    is_new = con.execute(f"SELECT 1 FROM {table} WHERE {where}",
                         [row[k] for k in keys]).fetchone() is None
    full = {**row, "first_seen": seen_at, "last_seen": seen_at}
    updates = ", ".join(f"{c}=excluded.{c}" for c in full if c not in keys and c != "first_seen")
    con.execute(
        f"INSERT INTO {table} ({', '.join(full)}) VALUES ({', '.join('?' * len(full))}) "
        f"ON CONFLICT({', '.join(keys)}) DO UPDATE SET {updates}",
        list(full.values()))
    return is_new


def snapshot_balance(con: sqlite3.Connection, account_id: str, seen_at: int) -> None:
    """Record the account's stored balance for today (local time); the last sync of the day wins."""
    con.execute(
        "INSERT INTO balance_history (account_id, day, balance_cents, available_balance_cents,"
        " balance_date, seen_at) "
        "SELECT id, date(?, 'unixepoch', 'localtime'), balance_cents, available_balance_cents,"
        " balance_date, ? FROM accounts WHERE id=? AND balance_cents IS NOT NULL "
        "ON CONFLICT(account_id, day) DO UPDATE SET balance_cents=excluded.balance_cents, "
        "available_balance_cents=excluded.available_balance_cents, "
        "balance_date=excluded.balance_date, seen_at=excluded.seen_at",
        (seen_at, seen_at, account_id))


def snapshot_holdings(con: sqlite3.Connection, account_id: str, holdings: list, seen_at: int) -> None:
    """Replace the account's positions for today (local time); the last sync of the day wins."""
    day = con.execute("SELECT date(?, 'unixepoch', 'localtime')", (seen_at,)).fetchone()[0]
    # Quotes already fetched today survive a re-sync, so repeat syncs do not spend API calls.
    kept = {(sym, desc): (price, qdate, fetched) for sym, desc, price, qdate, fetched in con.execute(
        "SELECT symbol, description, quote_price, quote_date, quote_fetched FROM holdings_history "
        "WHERE account_id=? AND day=? AND quote_price IS NOT NULL", (account_id, day))}
    con.execute("DELETE FROM holdings_history WHERE account_id=? AND day=?", (account_id, day))
    for h in holdings:
        cost = cents(h["cost_basis"]) if h.get("cost_basis") not in (None, "") else 0
        con.execute(
            "INSERT INTO holdings_history (account_id, day, symbol, description, shares, "
            "market_value_cents, cost_basis_cents, seen_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(account_id, day, symbol, description) DO UPDATE SET "
            "shares=excluded.shares, market_value_cents=excluded.market_value_cents, "
            "cost_basis_cents=excluded.cost_basis_cents, seen_at=excluded.seen_at",
            (account_id, day, h.get("symbol") or "", h.get("description") or "", h.get("shares"),
             cents(h["market_value"]) if h.get("market_value") not in (None, "") else None,
             cost or None, seen_at))
        price = kept.get((h.get("symbol") or "", h.get("description") or ""))
        if price and h.get("shares"):
            from .quotes import value_cents
            con.execute(
                "UPDATE holdings_history SET quote_price=?, quote_date=?, quote_fetched=?, value_cents=? "
                "WHERE account_id=? AND day=? AND symbol=? AND description=?",
                (*price, value_cents(h["shares"], price[0]), account_id, day,
                 h.get("symbol") or "", h.get("description") or ""))


def _json(value) -> str | None:
    return None if value is None else json.dumps(value, sort_keys=True)


def store(con: sqlite3.Connection, data: dict, seen_at: int | None = None) -> dict:
    """Write one API response. Returns counts of new and updated transactions."""
    seen_at = seen_at or int(time.time())
    counts = {"accounts": 0, "new": 0, "updated": 0}
    banks = {}
    for c in data.get("connections", []):
        banks[c["conn_id"]] = c.get("name")
        upsert(con, "connections", ("conn_id",), {
            k: c.get(k) for k in ("conn_id", "name", "org_id", "org_url", "sfin_url")}, seen_at)
    for acct in data.get("accounts", []):
        available = acct.get("available-balance")
        upsert(con, "accounts", ("id",), {
            "id": acct["id"], "name": acct.get("name"),
            # v2 names the bank on the connection; v1 has an org object per account.
            "org": banks.get(acct.get("conn_id")) or (acct.get("org") or {}).get("name"),
            "conn_id": acct.get("conn_id"), "extra": _json(acct.get("extra")),
            "available_balance_cents": None if available is None else cents(available),
            "currency": acct.get("currency"), "balance_cents": cents(acct["balance"]),
            "balance_date": acct.get("balance-date")}, seen_at)
        counts["accounts"] += 1
        snapshot_balance(con, acct["id"], seen_at)
        if acct.get("holdings") is not None:  # absent means unknown; an empty list means none held
            snapshot_holdings(con, acct["id"], acct["holdings"], seen_at)
        if con.execute("SELECT include FROM accounts WHERE id=?", (acct["id"],)).fetchone()[0] == 0:
            continue  # user excluded this account
        for t in acct.get("transactions", []):
            if t.get("pending"):
                continue  # pending ids can change once posted
            is_new = upsert(con, "transactions", ("account_id", "id"), {
                "account_id": acct["id"], "id": t["id"], "posted": t["posted"],
                "amount_cents": cents(t["amount"]), "description": t.get("description"),
                "payee": t.get("payee"), "memo": t.get("memo"),
                "transacted_at": t.get("transacted_at") or None,
                "extra": _json(t.get("extra"))}, seen_at)
            counts["new" if is_new else "updated"] += 1
    return counts
