"""Command line entry point."""
import sys
from datetime import date
from pathlib import Path

from . import accounts, archive, backup, categorize, daily, export, holdings, manual, move, networth, report, review, simplefin, sync

USAGE = """Usage:
    python simplefin_sync.py claim <SETUP_TOKEN>   # one time: exchanges setup token for an access URL
    python simplefin_sync.py discover              # list accounts and balances (1 request)
    python simplefin_sync.py accounts              # show accounts and their settings
    python simplefin_sync.py set-account <#> <kind> [--exclude] [--spending | --no-spending]
                                                   #   [--own-prices | --bank-prices]: value positions with our own quotes
                                                   # kind: checking savings credit loan investment other
    python simplefin_sync.py sync [days] [--force] # pull last N days (default 90)
    python simplefin_sync.py daily                 # the scheduled job: sync 7 days, alert on trouble
    python simplefin_sync.py status                # last good sync, request count, open alert
    python simplefin_sync.py categorize            # re-apply rules (also runs after every sync)
    python simplefin_sync.py add <amount> <description> [--venmo] [--category X] [--date YYYY-MM-DD]
                                                   # cash (default) or Venmo-balance purchase; refund = negative
    python simplefin_sync.py manual                # list manual entries
    python simplefin_sync.py manual remove <id>    # delete a manual entry
    python simplefin_sync.py move <YYYY-MM|clear> <text or key> [--date YYYY-MM-DD] [--all]
                                                   # count a transaction in another budget month
    python simplefin_sync.py export                # write exports/transactions.csv for Excel
    python simplefin_sync.py report [YYYY-MM]      # spending by budget group, vs last month, top merchants
    python simplefin_sync.py networth [days]       # balances by type and change over N days (default 30)
    python simplefin_sync.py holdings [--refresh]    # positions per investment account and overall allocation
    python simplefin_sync.py review                # write exports/review.csv: what still needs a category
    python simplefin_sync.py review apply          # save the categories you filled in
    python simplefin_sync.py replay                # rebuild rows from archived responses (no API calls)
    python simplefin_sync.py backup                # compressed snapshot into backups/
    python simplefin_sync.py restore <file.db.gz>  # replace the database with a snapshot

Requires: the "finances" conda environment (see environment.yml)
"""


def _add(args: list[str]) -> None:
    """add <amount> <description...> with options anywhere after the amount."""
    words, options, i = [], {}, 0
    while i < len(args):
        if args[i] == "--venmo":
            options["paid"] = "venmo"
        elif args[i] in ("--category", "--date") and i + 1 < len(args):
            options[args[i][2:]] = args[i + 1]
            i += 1
        elif args[i].startswith("--") and not args[i][2:].replace(".", "").isdigit():
            raise SystemExit(f"Unknown or incomplete option: {args[i]}")
        else:
            words.append(args[i])
        i += 1
    if len(words) < 2:
        raise SystemExit("Usage: add <amount> <description> [--venmo] [--category X] [--date YYYY-MM-DD]")
    try:
        day = date.fromisoformat(options["date"]) if "date" in options else None
    except ValueError:
        raise SystemExit("Date must look like 2026-11-14.")
    manual.add(words[0], " ".join(words[1:]), options.get("paid", "cash"), options.get("category"), day)


def _move(args: list[str]) -> None:
    words, day, everything, i = [], None, False, 1
    while i < len(args):
        if args[i] == "--all":
            everything = True
        elif args[i] == "--date" and i + 1 < len(args):
            try:
                day = date.fromisoformat(args[i + 1])
            except ValueError:
                raise SystemExit("Date must look like 2026-11-29.")
            i += 1
        elif args[i].startswith("--"):
            raise SystemExit(f"Unknown or incomplete option: {args[i]}")
        else:
            words.append(args[i])
        i += 1
    move.run(args[0], words, day, everything)


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) >= 2 and argv[0] == "claim":
        simplefin.claim(argv[1])
    elif argv and argv[0] == "sync":
        rest = [a for a in argv[1:] if a != "--force"]
        sync.sync(int(rest[0]) if rest else 90, force="--force" in argv)
    elif argv and argv[0] == "discover":
        sync.discover(force="--force" in argv)
    elif argv == ["accounts"]:
        accounts.show()
    elif len(argv) >= 3 and argv[0] == "set-account":
        flags = set(argv[3:])
        unknown = flags - {"--exclude", "--spending", "--no-spending", "--own-prices", "--bank-prices"}
        if unknown:
            raise SystemExit(f"Unknown option(s): {' '.join(sorted(unknown))}")
        spending = True if "--spending" in flags else False if "--no-spending" in flags else None
        own = True if "--own-prices" in flags else False if "--bank-prices" in flags else None
        accounts.configure(int(argv[1]), argv[2], "--exclude" not in flags, spending, own)
    elif argv == ["daily"]:
        raise SystemExit(daily.run())
    elif argv == ["status"]:
        daily.status()
    elif argv == ["categorize"]:
        categorize.run()
    elif len(argv) >= 3 and argv[0] == "add":
        _add(argv[1:])
    elif argv == ["manual"]:
        manual.listing()
    elif len(argv) == 3 and argv[:2] == ["manual", "remove"]:
        manual.remove(argv[2])
    elif len(argv) >= 3 and argv[0] == "move":
        _move(argv[1:])
    elif argv == ["export"]:
        print(f"{export.run()} transactions written to {export.transactions_file()}")
    elif argv and argv[0] == "report" and len(argv) <= 2:
        report.run(argv[1] if len(argv) == 2 else None)
    elif argv and argv[0] == "networth" and len(argv) <= 2 and (len(argv) == 1 or argv[1].isdigit()):
        networth.run(int(argv[1]) if len(argv) == 2 else networth.DEFAULT_DAYS)
    elif argv in (["holdings"], ["holdings", "--refresh"]):
        holdings.run(refresh=len(argv) == 2)
    elif argv == ["review"]:
        review.export()
    elif argv == ["review", "apply"]:
        review.apply()
    elif argv == ["replay"]:
        archive.replay()
    elif argv == ["backup"]:
        print(f"Backup written to {backup.backup()}")
    elif len(argv) == 2 and argv[0] == "restore":
        backup.restore(Path(argv[1]))
    else:
        print(USAGE)
