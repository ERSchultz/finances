"""Data conventions. See "Data conventions" in CLAUDE.md."""
from datetime import date, datetime


def spend_cents(amount_cents: int) -> int:
    """Stored sign (negative = money out) -> display sign (positive = spending)."""
    return -amount_cents


def budget_month(posted: int, transacted_at: int | None = None, override: str | None = None) -> str:
    """'YYYY-MM' that reports and exports count a transaction in."""
    return override or txn_date(posted, transacted_at).strftime("%Y-%m")


def txn_date(posted: int, transacted_at: int | None = None) -> date:
    """Local calendar date of a transaction, preferring the purchase time."""
    return datetime.fromtimestamp(transacted_at or posted).date()
