"""Pull transactions from SimpleFIN into the database."""
import math
import time

from . import accounts, backup, categorize, config, db, export, quotes, simplefin

CHUNK_DAYS = 45  # the bridge warns (gen.api) above this and may start capping
# The bridge disables the access token above 24 requests a day. Stay well under.
DAILY_BUDGET = 10


def requests_last_day(con) -> int:
    return con.execute("SELECT COALESCE(SUM(request_count), 0) FROM sync_runs WHERE started_at > ?",
                       (int(time.time()) - 86400,)).fetchone()[0]


def check_budget(con, needed: int, force: bool) -> None:
    used = requests_last_day(con)
    if used + needed > DAILY_BUDGET and not force:
        raise SystemExit(
            f"Refusing to sync: needs {needed} request(s), {used} already made in the last 24h, "
            f"budget is {DAILY_BUDGET}. SimpleFIN disables the token above 24/day. "
            "Use --force to override.")


def sync(days: int, force: bool = False) -> None:
    if days < 1:
        raise SystemExit("days must be at least 1")
    con = db.connect()
    check_budget(con, math.ceil(days / CHUNK_DAYS), force)
    end = int(time.time())
    start = end - days * 86400
    windows = []
    while start < end:
        windows.append((start, min(start + CHUNK_DAYS * 86400, end)))
        start = windows[-1][1]
    run(con, "sync", windows)


def discover(force: bool = False) -> None:
    """One request listing accounts and balances, no transactions."""
    con = db.connect()
    check_budget(con, 1, force)
    try:
        run(con, "discover", [(None, None)])
    finally:
        accounts.show()  # even if one bank reported an error


def run(con, command: str, windows: list) -> None:
    """Make one request per window, logging everything in sync_runs."""
    run_id = con.execute(
        "INSERT INTO sync_runs (command, started_at, window_start, window_end) VALUES (?,?,?,?)",
        (command, int(time.time()), windows[0][0], windows[-1][1])).lastrowid
    con.commit()

    def log(sql, *values):
        con.execute(f"UPDATE sync_runs SET {sql} WHERE id=?", (*values, run_id))
        con.commit()

    failed = False
    total = 0
    try:
        for start, end in windows:
            log("request_count = request_count + 1")  # counted even if the request fails
            data = simplefin.fetch(start, end, balances_only=command == "discover")
            failed = failed or simplefin.has_fatal_error(data)
            counts = db.store(con, data)
            total += counts["new"] + counts["updated"]
            messages = "".join(m + "\n" for m in simplefin.error_messages(data))
            log("accounts = MAX(accounts, ?), new = new + ?, updated = updated + ?, "
                "messages = messages || ?",
                counts["accounts"], counts["new"], counts["updated"], messages)
    except BaseException as error:
        con.rollback()
        log("outcome = 'failed', finished_at = ?, messages = messages || ?",
            int(time.time()), f"{type(error).__name__}: {error}\n")
        con.close()
        raise
    log("outcome = ?, finished_at = ?", "bank_error" if failed else "ok", int(time.time()))
    categorize.apply(con)
    quotes.apply(con)
    export.run(con)
    con.close()
    if command == "sync":
        print(f"Synced {total} transactions into {config.DB_FILE}")
    print(f"Backup written to {backup.backup()}")
    if failed:
        raise SystemExit("Sync finished, but at least one bank or account failed (see messages above).")
