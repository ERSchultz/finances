import subprocess
import time

import pytest

from finances import daily, db, notify, sync
from helpers import fake_bridge

OK = '{"errlist": [], "accounts": []}'


@pytest.fixture(autouse=True)
def toasts(monkeypatch):
    """Never pop a real notification from a test. Records what would have been shown."""
    shown = []
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: shown.append(kw["env"]["FIN_BODY"]))
    return shown


def test_clean_run_logs_and_stays_quiet(monkeypatch, toasts):
    fake_bridge(monkeypatch, OK)
    assert daily.run() == 0
    assert daily.log_file().read_text().strip().endswith("ok")
    assert toasts == [] and notify.current_alert() is None


def test_bank_error_raises_alert_then_clears_when_fixed(monkeypatch, toasts):
    from helpers import FIXTURE_TEXT
    fake_bridge(monkeypatch, FIXTURE_TEXT)  # contains a re-authentication error
    assert daily.run() == 1
    assert "PROBLEM" in daily.log_file().read_text()
    assert len(toasts) == 1 and "re-authenticate" in notify.current_alert()
    fake_bridge(monkeypatch, OK)
    assert daily.run() == 0
    assert notify.current_alert() is None


def test_quota_warning_alerts_even_though_sync_succeeded(monkeypatch, toasts):
    fake_bridge(monkeypatch, '{"errlist": [], "errors": ["Daily request limit nearly reached"], "accounts": []}')
    assert daily.run() == 1
    assert "request limit" in notify.current_alert()


def test_budget_refusal_and_crash_are_reported(monkeypatch, toasts):
    con = db.connect()
    con.execute("INSERT INTO sync_runs (command, started_at, request_count) VALUES ('sync', ?, ?)",
                (int(time.time()), sync.DAILY_BUDGET))
    con.commit()
    con.close()
    assert daily.run() == 1
    assert "Refusing to sync" in notify.current_alert()

    def boom(days):
        raise RuntimeError("disk full")

    monkeypatch.setattr(sync, "sync", boom)
    assert daily.run() == 1
    assert "RuntimeError: disk full" in notify.current_alert()


def test_status_flags_stale_data(capsys):
    daily.status()
    assert "never" in capsys.readouterr().out
