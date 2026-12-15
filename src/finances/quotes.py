"""Our own valuation of positions, for accounts whose bank-supplied values are unreliable.

value = shares x latest close from Alpha Vantage (GLOBAL_QUOTE). Only ticker symbols leave the
machine. The free tier allows 25 requests a day, so each symbol is fetched at most once per local
day. A failed lookup is a warning, never an error: the position then shows as "no price".
"""
import os
import time
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import requests

from . import config

URL = "https://www.alphavantage.co/query"
PAUSE = 1.5  # seconds between requests: the free tier allows 1 a second
MAX_PER_RUN = 20  # stay under the free tier's 25 a day, leaving room for a manual refresh


class QuoteError(Exception):
    pass


def api_key() -> str | None:
    key = os.environ.get("FINANCES_ALPHAVANTAGE_KEY")
    if not key and config.QUOTE_KEY_FILE.exists():
        key = config.QUOTE_KEY_FILE.read_text().strip()
    return key or None


def fetch_one(symbol: str, key: str) -> tuple[str, str]:
    """(price as decimal text, trading day) for one symbol. Raises QuoteError."""
    try:
        resp = requests.get(URL, params={"function": "GLOBAL_QUOTE", "symbol": symbol, "apikey": key},
                            headers={"User-Agent": "finances-quotes"}, timeout=30)
        resp.raise_for_status()
        body = resp.json()
    except (requests.RequestException, ValueError) as error:
        raise QuoteError(f"{symbol}: {type(error).__name__}") from None
    quote = body.get("Global Quote") or {}
    price, day = quote.get("05. price"), quote.get("07. latest trading day")
    if not price or not day:
        # Throttling and bad keys arrive as a 200 with a "Note"/"Information" message instead.
        note = body.get("Note") or body.get("Information") or body.get("Error Message") or "no quote"
        raise QuoteError(f"{symbol}: {str(note)[:120]}")
    try:
        Decimal(price)
    except InvalidOperation:
        raise QuoteError(f"{symbol}: unreadable price") from None
    return price, day


def value_cents(shares: str, price: str) -> int:
    return int((Decimal(shares) * Decimal(price) * 100).quantize(Decimal(1), ROUND_HALF_UP))


def apply(con, force: bool = False) -> int:
    """Price the latest holdings of every own_prices account. Returns the symbols fetched.

    Symbols already quoted today are skipped unless `force`. Never raises on lookup trouble.
    """
    today = con.execute("SELECT date('now', 'localtime')").fetchone()[0]
    rows = con.execute(
        "SELECT h.account_id, h.day, h.symbol, h.description, h.shares, h.value_cents, h.quote_fetched "
        "FROM holdings_history h JOIN accounts a ON a.id = h.account_id "
        "WHERE a.own_prices = 1 AND h.symbol <> '' AND h.day = "
        "(SELECT MAX(day) FROM holdings_history WHERE account_id = h.account_id)").fetchall()
    stale = {r[2] for r in rows if force or r[5] is None or r[6] != today}
    if not stale:
        return 0
    key = api_key()
    if key is None:
        print(f"No quote API key: put an Alpha Vantage key in {config.QUOTE_KEY_FILE} "
              "(or set FINANCES_ALPHAVANTAGE_KEY). Positions will show as 'no price'.")
        return 0
    quotes, fetched = {}, 0
    for number, symbol in enumerate(sorted(stale)[:MAX_PER_RUN]):
        if number:
            time.sleep(PAUSE)
        try:
            quotes[symbol] = fetch_one(symbol, key)
            fetched += 1
        except QuoteError as error:
            print(f"Quote lookup failed: {error}")
            if "rate limit" in str(error).lower() or "requests per day" in str(error).lower():
                break  # the rest would be refused too
    for account_id, day, symbol, description, shares, *_ in rows:
        if symbol in quotes and shares:
            price, quote_day = quotes[symbol]
            con.execute(
                "UPDATE holdings_history SET quote_price=?, quote_date=?, quote_fetched=?, value_cents=? "
                "WHERE account_id=? AND day=? AND symbol=? AND description=?",
                (price, quote_day, today, value_cents(shares, price), account_id, day, symbol, description))
    con.commit()
    return fetched
