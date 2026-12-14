import json

from finances import accounts, cli, db, sync
from helpers import FIXTURE_TEXT, fake_bridge

DATA = json.loads(FIXTURE_TEXT)
DATA["errlist"] = []


def test_discover_is_one_balances_only_request(monkeypatch, capsys):
    calls = fake_bridge(monkeypatch, json.dumps(DATA))
    sync.discover()
    assert len(calls) == 1
    assert calls[0]["params"] == {"version": "2", "balances-only": 1}
    assert "NOT REVIEWED" in capsys.readouterr().out


def test_settings_survive_resync_and_excluded_accounts_get_no_transactions(capsys):
    con = db.connect()
    db.store(con, {**DATA, "accounts": [{**a, "transactions": []} for a in DATA["accounts"]]})
    con.commit()
    # Ordered by bank then name: 1 = Card, 2 = Checking
    cli.main(["set-account", "2", "checking", "--exclude"])
    cli.main(["set-account", "1", "credit"])
    db.store(con, DATA)
    assert con.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 0
    assert con.execute("SELECT kind, include, counts_as_spending FROM accounts ORDER BY name"
                       ).fetchall() == [("credit", 1, 1), ("checking", 0, 0)]
    accounts.show()
    assert "excluded" in capsys.readouterr().out
