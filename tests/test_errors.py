import json

import pytest

from finances import db, simplefin, sync
from helpers import fake_bridge


def test_version_is_pinned_and_both_error_lists_are_shown(monkeypatch, capsys):
    body = {"errlist": [{"code": "act.missingdata", "msg": "gap", "account_id": "A"}],
            "errors": ["Too many requests today"], "accounts": []}
    calls = fake_bridge(monkeypatch, json.dumps(body))
    data = simplefin.fetch(0, 100)
    out = capsys.readouterr().out
    assert calls[0]["params"]["version"] == "2"
    assert "[act.missingdata] gap (account_id=A)" in out
    assert "Too many requests today" in out
    assert not simplefin.has_fatal_error(data)


def test_auth_error_exits_nonzero_but_keeps_good_data(monkeypatch, capsys):
    fake_bridge(monkeypatch)  # fixture contains a con.auth error
    with pytest.raises(SystemExit) as exit_info:
        sync.sync(30)
    assert exit_info.value.code != 0
    assert "re-authenticate" in capsys.readouterr().out
    assert db.connect().execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 2


def test_credentials_are_not_in_the_request_url(monkeypatch):
    calls = fake_bridge(monkeypatch)
    simplefin.fetch(0, 100)
    assert "secret" not in calls[0]["url"]
