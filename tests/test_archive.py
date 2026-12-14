from finances import archive, config, db, simplefin
from helpers import fake_bridge


def rows():
    con = db.connect()
    try:
        return con.execute("SELECT account_id, id, amount_cents FROM transactions ORDER BY id").fetchall()
    finally:
        con.close()


def test_each_request_is_archived_and_replay_rebuilds(monkeypatch):
    fake_bridge(monkeypatch)
    data = simplefin.fetch(0, 100)
    assert len(list(archive.raw_dir().iterdir())) == 1
    con = db.connect()
    db.store(con, data)
    con.commit()
    con.close()
    original = rows()
    config.DB_FILE.unlink()
    archive.replay()
    assert rows() == original and len(original) == 2
