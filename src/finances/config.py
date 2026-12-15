"""File locations. Each can be overridden with an environment variable."""
import os
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parents[2]


def _default_data_dir() -> Path:
    # Live data stays outside the repo (and out of OneDrive): it holds credentials,
    # and SQLite is unsafe on synced folders.
    if os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "Finances"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "finances"


def _rules_dir() -> Path:
    """Your own rules/ if you have one, otherwise the generic rules.example/ shipped with the repo."""
    if os.environ.get("FINANCES_RULES_DIR"):
        return Path(os.environ["FINANCES_RULES_DIR"])
    own = REPO_DIR / "rules"
    return own if own.is_dir() else REPO_DIR / "rules.example"


DATA_DIR = Path(os.environ.get("FINANCES_DATA_DIR") or _default_data_dir())
ACCESS_FILE = DATA_DIR / "simplefin_access_url.txt"
# Alpha Vantage API key for stock quotes (or set FINANCES_ALPHAVANTAGE_KEY).
QUOTE_KEY_FILE = DATA_DIR / "alphavantage_key.txt"
DB_FILE = DATA_DIR / "finance.db"
# Compressed snapshots only; point this at a synced folder if you want off-machine copies.
BACKUP_DIR = Path(os.environ.get("FINANCES_BACKUP_DIR") or REPO_DIR / "backups")
RULES_DIR = _rules_dir()
EXPORT_DIR = Path(os.environ.get("FINANCES_EXPORT_DIR") or REPO_DIR / "exports")
