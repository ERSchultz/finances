"""The unattended daily job, run by Task Scheduler: sync, log, and raise an alert on trouble."""
import time
from datetime import datetime

from . import config, db, notify, sync

DAYS = 7  # one request; overlaps the previous run so late-posting transactions are caught
STALE_HOURS = 36


def log_file():
    return config.DATA_DIR / "daily.log"


def last_ok_hours(con) -> float | None:
    row = con.execute("SELECT MAX(finished_at) FROM sync_runs WHERE outcome = 'ok'").fetchone()[0]
    return None if row is None else (time.time() - row) / 3600


def run() -> int:
    """Returns the process exit code: 0 if the sync was clean."""
    con = db.connect()
    first = con.execute("SELECT COALESCE(MAX(id), 0) FROM sync_runs").fetchone()[0]
    con.close()
    problems = []
    try:
        sync.sync(DAYS)
    except SystemExit as stop:
        problems.append(str(stop.code) if isinstance(stop.code, str) else f"stopped (exit {stop.code})")
    except Exception as error:  # a crash at 6 a.m. must still reach the user
        problems.append(f"{type(error).__name__}: {error}")
    con = db.connect()
    for outcome, messages in con.execute(
            "SELECT outcome, messages FROM sync_runs WHERE id > ?", (first,)):
        if messages.strip():
            problems.append(messages.strip())  # includes quota warnings, which come before a disable
        elif outcome not in ("ok", "bank_error"):
            problems.append(f"sync outcome: {outcome}")
    con.close()
    problems = list(dict.fromkeys(problems))
    status = "PROBLEM: " + " | ".join(problems).replace("\n", " ") if problems else "ok"
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(log_file(), "a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M} {status}\n")
    if problems:
        notify.raise_alert("Finances sync needs attention", "\n".join(problems))
        return 1
    notify.clear_alert()
    return 0


def status() -> None:
    con = db.connect()
    hours = last_ok_hours(con)
    used = sync.requests_last_day(con)
    con.close()
    print("Last successful sync: " + ("never" if hours is None else f"{hours:.1f} hours ago"
          + ("  (STALE)" if hours > STALE_HOURS else "")))
    print(f"SimpleFIN requests in the last 24h: {used} (limit 24, our budget {sync.DAILY_BUDGET})")
    alert = notify.current_alert()
    print("Open alert:\n" + alert if alert else "No open alert.")
    if log_file().exists():
        print("Recent runs:\n" + "".join(log_file().read_text(encoding="utf-8").splitlines(True)[-5:]), end="")
