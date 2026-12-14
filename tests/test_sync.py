import pytest
import requests

from finances import db, sync
from helpers import fake_bridge

OK = '{"errlist": [], "accounts": []}'


def runs():
    con = db.connect()
    try:
        return con.execute("SELECT request_count, outcome, messages FROM sync_runs ORDER BY id").fetchall()
    finally:
        con.close()


def test_ninety_days_is_two_requests(monkeypatch):
    calls = fake_bridge(monkeypatch, OK)
    sync.sync(90)
    assert len(calls) == 2
    assert runs() == [(2, "ok", "")]


def test_longer_sync_is_chunked(monkeypatch):
    calls = fake_bridge(monkeypatch, OK)
    sync.sync(200)
    assert len(calls) == 5


def test_oversized_sync_refused_without_force(monkeypatch):
    calls = fake_bridge(monkeypatch, OK)
    with pytest.raises(SystemExit, match="Refusing"):
        sync.sync(1500)
    assert calls == []
    sync.sync(1500, force=True)
    assert len(calls) == 34


def test_daily_budget_counts_earlier_runs(monkeypatch):
    calls = fake_bridge(monkeypatch, OK)
    for _ in range(sync.DAILY_BUDGET):
        sync.sync(1)
    with pytest.raises(SystemExit, match="Refusing"):
        sync.sync(1)
    assert len(calls) == sync.DAILY_BUDGET


def test_failed_request_is_logged_and_counted(monkeypatch):
    fake_bridge(monkeypatch, "denied", status=403)
    with pytest.raises(requests.HTTPError):
        sync.sync(1)
    [(count, outcome, messages)] = runs()
    assert (count, outcome) == (1, "failed")
    assert "403" in messages and "secret" not in messages


def test_bank_error_is_recorded(monkeypatch):
    fake_bridge(monkeypatch)
    with pytest.raises(SystemExit):
        sync.sync(1)
    assert runs()[0][1] == "bank_error"
    assert "con.auth" in runs()[0][2]
