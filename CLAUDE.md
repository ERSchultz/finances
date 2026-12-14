# Project Instructions for AI Agents

## Build & Test

Python 3.12 (conda env `finances`, see `environment.yml`, or any venv with `requirements.txt`).

```bash
python -m pytest -q              # offline; tests block network access
python simplefin_sync.py         # usage for all commands
python tools/make_demo.py        # regenerate examples/ from synthetic data
```

SimpleFIN disables the access token above 24 requests a day: never use real `discover` or `sync` calls to test code. Use fixtures, or `replay`.

## Architecture Overview

SimpleFIN Bridge -> Python -> SQLite -> Excel (read-only).

- `simplefin_sync.py`: the single CLI entry point.
- `src/finances/`: `cli` (commands), `sync`, `simplefin` (API client), `db` (schema migrations and writes), `accounts` (per-account settings), `categorize` (applies `rules/transfers.csv` then `rules/merchants.csv`), `review` (category fixes through `exports/review.csv`), `export` + `workbook` (`exports/transactions.csv` and `Finances_view.xlsx`, rebuilt after every sync and review), `report` (terminal summary), `manual` (cash/Venmo entries), `move` (budget-month override), `daily` + `notify` (scheduled sync, alerts), `archive` (raw responses, replay), `backup`, `config` (paths, env overrides), `conventions`.
- Live data is outside the repo (`%LOCALAPPDATA%\Finances`, or `~/.local/share/finances`); `backups/` holds compressed snapshots.
- `rules/` is the user's own, gitignored; `rules.example/` is the generic default and what tests use.
- `tests/`: pytest, offline, fixture JSON. `tools/`: one-off scripts. `examples/`: generated from synthetic data, never real data. `exports/`, `backups/`: generated, ignored by git.

## Conventions & Patterns

### Data conventions
- **Amounts** are stored as integer cents with SimpleFIN's sign: negative = money out. Never store floats.
- **Display sign** follows the Excel workbooks: spending is positive, refunds negative. Flip only in reports and exports, using `spend_cents()` in `src/finances/conventions.py`.
- **Month bucketing** uses local time, preferring `transacted_at` (purchase date) over `posted`. Use `txn_date()` in the same module.
- **Categories** live in `rules/categories.csv`; old Excel names map through `rules/category_aliases.csv`. One category per transaction. `kind=excluded` rows never count as spending.
- **Reimbursements and refunds** get the category of the original expense, so the money coming in reduces that category's total (a roommate paying back half of utilities is categorized `Utilities`). There is no separate Reimbursement category. Exception: work expenses an employer reimburses are `Work Expense` (excluded), both the charge and the payback.
- **Checks** are not expected going forward: never auto-categorize one; leave it for manual review.
- **Social is always reviewed.** It depends on context, so rules and LLM suggestions never finalize it: categories with `always_review=yes` in `rules/categories.csv` go to the review list, as does any merchant whose history includes Social.
- **Source of truth** is the database. Excel only reads exports; category fixes go through a review file or command, never by editing Excel.
- **Privacy:** never commit real transactions, account names, the access URL, or personal rules. Examples and tests use made-up data only.
