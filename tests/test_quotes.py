import json
import sqlite3

import requests

from finances import accounts, cli, config, db, holdings, quotes
from helpers import FakeResponse

PRICES = {"QQQM": ("260.2", "2026-12-12"), "VTI": ("344.55", "2026-12-12")}


def fake_quotes(monkeypatch, prices=PRICES, body=None):
    calls = []
    monkeypatch.setattr(quotes, "PAUSE", 0)

    def get(url, params=None, **kwargs):
        calls.append(params["symbol"])
        if body is not None:
            return FakeResponse(json.dumps(body))
        price = prices.get(params["symbol"])
        quote = {"05. price": price[0], "07. latest trading day": price[1]} if price else {}
        return FakeResponse(json.dumps({"Global Quote": quote}))

    monkeypatch.setattr(requests, "get", get)
    return calls


def setup_roth(con, own=True, balance=6754005):
    con.execute("INSERT INTO accounts (id, name, org, balance_cents, own_prices) "
                "VALUES ('r', 'Roth', 'E*Trade', ?, ?)", (balance, int(own)))
    for symbol, shares, bank_value in (("QQQM", "204.445", 65627), ("VTI", "25.062", 2231)):
        con.execute("INSERT INTO holdings_history (account_id, day, symbol, shares, market_value_cents) "
                    "VALUES ('r', date('now', 'localtime'), ?, ?, ?)", (symbol, shares, bank_value))
    con.commit()


def test_value_is_exact_decimal_math():
    assert quotes.value_cents("204.445", "260.2") == 5319659      # 53,196.59 (GUI shows 53,200.68 from an unrounded price)
    assert quotes.value_cents("0.006", "100.00") == 60


def test_apply_prices_own_price_accounts_and_ignores_the_banks_value(monkeypatch):
    monkeypatch.setenv("FINANCES_ALPHAVANTAGE_KEY", "k")
    calls = fake_quotes(monkeypatch)
    con = db.connect()
    setup_roth(con)
    assert quotes.apply(con) == 2 and sorted(calls) == ["QQQM", "VTI"]
    assert con.execute("SELECT value_cents, quote_price, quote_date FROM holdings_history "
                       "WHERE symbol='QQQM'").fetchone() == (5319659, "260.2", "2026-12-12")
    text = holdings.build(con)
    assert "53,196.59" in text and "656.27" not in text
    assert "Cash (balance - positions)" in text and "UNRELIABLE" not in text
    assert "quotes as of 2026-12-12" in text


def test_second_run_the_same_day_makes_no_requests(monkeypatch):
    monkeypatch.setenv("FINANCES_ALPHAVANTAGE_KEY", "k")
    calls = fake_quotes(monkeypatch)
    con = db.connect()
    setup_roth(con)
    quotes.apply(con)
    calls.clear()
    assert quotes.apply(con) == 0 and calls == []
    assert quotes.apply(con, force=True) == 2          # holdings --refresh


def test_resync_keeps_todays_quotes(monkeypatch):
    monkeypatch.setenv("FINANCES_ALPHAVANTAGE_KEY", "k")
    fake_quotes(monkeypatch)
    con = db.connect()
    setup_roth(con)
    quotes.apply(con)
    data = {"accounts": [{"id": "r", "balance": "67540.05", "holdings": [
        {"symbol": "QQQM", "description": "", "shares": "204.445", "market_value": "1.00"}]}]}
    db.store(con, data)
    assert con.execute("SELECT value_cents, quote_fetched IS NOT NULL FROM holdings_history "
                       "WHERE symbol='QQQM'").fetchone() == (5319659, 1)


def test_failed_lookup_warns_and_shows_no_price(monkeypatch, capsys):
    monkeypatch.setenv("FINANCES_ALPHAVANTAGE_KEY", "k")
    fake_quotes(monkeypatch, prices={"QQQM": PRICES["QQQM"]})        # VTI returns no quote
    con = db.connect()
    setup_roth(con)
    quotes.apply(con)
    assert "VTI: no quote" in capsys.readouterr().out
    text = holdings.build(con)
    assert "no price" in text and "cash is not computed" in text


def test_throttle_message_and_missing_key_are_not_errors(monkeypatch, capsys):
    con = db.connect()
    setup_roth(con)
    assert quotes.apply(con) == 0 and "No quote API key" in capsys.readouterr().out
    monkeypatch.setenv("FINANCES_ALPHAVANTAGE_KEY", "k")
    fake_quotes(monkeypatch, body={"Information": "rate limit is 25 requests per day"})
    assert quotes.apply(con) == 0 and "rate limit" in capsys.readouterr().out


def test_no_requests_when_no_account_uses_own_prices(monkeypatch):
    monkeypatch.setenv("FINANCES_ALPHAVANTAGE_KEY", "k")
    con = db.connect()
    setup_roth(con, own=False)
    assert quotes.apply(con) == 0                      # the autouse fixture would fail on any request


def test_positions_worth_more_than_balance_are_flagged(monkeypatch):
    monkeypatch.setenv("FINANCES_ALPHAVANTAGE_KEY", "k")
    fake_quotes(monkeypatch)
    con = db.connect()
    setup_roth(con, balance=1000000)
    quotes.apply(con)
    assert "! Positions are worth" in holdings.build(con)


def test_set_account_own_prices_flag_sticks_across_reconfigure(capsys):
    con = db.connect()
    con.execute("INSERT INTO accounts (id, name, org) VALUES ('r', 'Roth', 'E*Trade')")
    con.commit()
    cli.main(["set-account", "1", "investment", "--exclude", "--own-prices"])
    cli.main(["set-account", "1", "investment", "--exclude"])           # flag not mentioned: unchanged
    assert con.execute("SELECT own_prices FROM accounts").fetchone() == (1,)
    assert "own prices" in capsys.readouterr().out
    cli.main(["set-account", "1", "investment", "--exclude", "--bank-prices"])
    assert con.execute("SELECT own_prices FROM accounts").fetchone() == (0,)


def test_version_10_database_upgrades(tmp_path):
    old = sqlite3.connect(config.DB_FILE)
    for script in db.MIGRATIONS[:10]:
        old.executescript(script)
    old.execute("PRAGMA user_version = 10")
    old.execute("INSERT INTO accounts (id) VALUES ('a')")
    old.commit()
    old.close()
    con = db.connect()
    assert con.execute("SELECT own_prices FROM accounts").fetchone() == (None,)
    assert con.execute("PRAGMA user_version").fetchone()[0] == len(db.MIGRATIONS)
