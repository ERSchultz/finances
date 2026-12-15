# Finances

Automatically pull your bank and credit-card transactions, categorize them with rules you control, and look at the result in a terminal report and an Excel workbook.

```
SimpleFIN Bridge  ->  Python  ->  SQLite  ->  CSV + Excel (read-only views)
```

- **No manual entry.** Transactions arrive through [SimpleFIN Bridge](https://beta-bridge.simplefin.org/) (about $15/year), which holds your bank logins, not this project.
- **Your data stays on your machine.** Database, raw responses and credentials live outside the repo. Nothing is sent anywhere but SimpleFIN.
- **Rules first, you decide the rest.** CSV rules categorize what they know; everything else goes into a `review.csv` you fill in from Excel. Your answers are remembered.
- **Budget-minded.** Monthly targets per category, spending vs. last month, and a savings line. Refunds and reimbursements reduce the category they came from.
- **Cash and Venmo too.** Add entries by hand with one command.

Is this for you? Look at [`examples/`](examples) first. Everything there is generated from invented data.

## What it produces

**Terminal report** (`python simplefin_sync.py report 2026-11`, full file: [`examples/report.txt`](examples/report.txt)):

```
Spending for 2026-11 (change vs 2026-10)

Food                   594.36     -208.43  of 400.00  (over by 194.36)
Social                 183.15      -21.81  of 200.00  (under by 16.85)
Misc                   353.98     -136.60  of 500.00  (under by 146.02)
  Misc                 146.57     -170.58
  Transportation       207.41      +33.98
Fixed                1,653.87       +0.00  of 2,000.00  (under by 346.13)
  Rent               1,450.00       +0.00
  ...
-----------------------------------------
Total spending       2,785.36     -366.84

Income               4,960.00       +0.00
Left over            2,174.64
```

**Excel workbook** ([`examples/Finances_view.xlsx`](examples/Finances_view.xlsx)): a `Month` sheet (spending by category against targets), a `By month` sheet (trend and savings), and a `Transactions` sheet. It is rebuilt after every sync and holds live formulas, but it is a *view*: never edit it. The database is the source of truth.

**Transactions export** ([`examples/transactions.csv`](examples/transactions.csv)): one row per transaction with date, budget month, category, group and a stable id. Spending is positive, refunds negative.

**Review list** ([`examples/review.csv`](examples/review.csv)): what the rules could not decide, with a suggestion where there is one. Type a category (or `y` to accept the suggestion), save, run `review apply`.

## Quick start

Requires Python 3.12. Windows is the main target (toast alerts and the scheduler script are Windows-only); everything else works on macOS and Linux.

```bash
git clone <this repo> && cd finances
pip install -r requirements.txt          # or: conda env create -f environment.yml
python -m pytest -q                      # offline, should all pass

# Try it without any bank: regenerate the sample outputs
python tools/make_demo.py
```

Then connect your real accounts. The full walkthrough, including SimpleFIN signup and rate limits, is in **[docs/simplefin-setup.md](docs/simplefin-setup.md)**. In short:

```bash
python simplefin_sync.py claim <SETUP_TOKEN>     # once
python simplefin_sync.py discover                # list accounts
python simplefin_sync.py set-account 1 checking  # tell it what each account is
python simplefin_sync.py sync 90                 # first import
python simplefin_sync.py review                  # write exports/review.csv; fill it in
python simplefin_sync.py review apply
python simplefin_sync.py report
```

After each sync the CSV and workbook in `exports/` are refreshed.

## Your rules

Categorization is driven by four small CSV files. The repo ships generic ones in [`rules.example/`](rules.example). To make them yours:

```bash
cp -r rules.example rules      # rules/ is gitignored, so your merchants stay private
```

| File | Purpose |
|---|---|
| `categories.csv` | Category names, parent/group, kind (`spending`, `income`, `excluded`), monthly target, `always_review` |
| `transfers.csv` | Money moving between your own accounts and card payments (excluded from spending) |
| `merchants.csv` | Regex on the bank's description -> category. First match wins. `review=yes` means "suggest, but ask me" |
| `category_aliases.csv` | Maps old spreadsheet category names to current ones (only used by `tools/extract_history.py`) |

Rules never overwrite a category you set yourself.

## Commands

Run `python simplefin_sync.py` with no arguments for the full list. The common ones:

| Command | What it does |
|---|---|
| `sync [days]` | Pull recent transactions (default 90), recategorize, refresh exports, back up |
| `daily` | Scheduled job: sync 7 days, raise an alert on trouble |
| `status` | Last good sync, requests used today, any open alert |
| `report [YYYY-MM]` | Spending vs. target and last month, top merchants |
| `holdings` | Positions in each investment account and allocation across all of them |
| `networth [days]` | Balances by type (cash, investments, debts) and change over N days |
| `review` / `review apply` | Fill in missing categories via `exports/review.csv` |
| `add 12.50 "lunch" [--venmo] [--category Food] [--date 2026-11-14]` | Cash or Venmo purchase; refunds are negative |
| `move 2026-12 <text>` | Count a transaction in a different budget month |
| `replay` | Rebuild the database from archived raw responses, no API calls |
| `backup` / `restore <file>` | Compressed snapshots of the database |

## Where things live

| What | Where | In git? |
|---|---|---|
| Database, raw responses, SimpleFIN access URL | `%LOCALAPPDATA%\Finances` or `~/.local/share/finances` (override: `FINANCES_DATA_DIR`) | No |
| Exports and workbook | `exports/` (`FINANCES_EXPORT_DIR`) | No |
| Backups | `backups/` (`FINANCES_BACKUP_DIR`) | No |
| Your rules | `rules/` (`FINANCES_RULES_DIR`) | No |
| Generic rules, samples | `rules.example/`, `examples/` | Yes |

Design notes: amounts are integer cents (no floats); months follow the purchase date in local time; every transaction has one category; `excluded` categories (transfers, card payments, work expenses) never count as spending.

## Development

```bash
python -m pytest -q              # tests block network access on purpose
python tools/make_demo.py        # regenerate examples/
```

The SimpleFIN token is disabled above 24 requests a day, so never test with live `sync`/`discover`. Use the fixtures in `tests/fixtures/` or `replay`. See [CLAUDE.md](CLAUDE.md) for conventions.

## Disclaimer

Personal project, provided as is. It reads data and writes only to its own folders, but you are trusting it with financial information: read the code, keep your access URL secret, and check the numbers against your statements. Not affiliated with SimpleFIN.

## License

MIT, see [LICENSE](LICENSE).
