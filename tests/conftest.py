import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from finances import config  # noqa: E402


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Every test gets throwaway paths and no network."""
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(config, "DATA_DIR", data)
    monkeypatch.setattr(config, "ACCESS_FILE", data / "access.txt")
    monkeypatch.setattr(config, "DB_FILE", data / "finance.db")
    monkeypatch.setattr(config, "QUOTE_KEY_FILE", data / "quote_key.txt")
    monkeypatch.delenv("FINANCES_ALPHAVANTAGE_KEY", raising=False)
    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "backups")
    monkeypatch.setattr(config, "EXPORT_DIR", tmp_path / "exports")
    # Always the generic rules shipped with the repo, never a developer's private rules/.
    monkeypatch.setattr(config, "RULES_DIR", config.REPO_DIR / "rules.example")

    def no_network(*args, **kwargs):
        raise AssertionError("tests must not touch the network")

    monkeypatch.setattr(requests, "get", no_network)
    monkeypatch.setattr(requests, "post", no_network)
    return tmp_path
