# SimpleFIN Bridge setup

[SimpleFIN Bridge](https://beta-bridge.simplefin.org/) is a small paid service (about $15/year at the time of writing; check the site) that connects to your banks and cards and exposes your transactions through a simple read-only API. This project is a client for it. You never give this project your bank passwords, only the bridge does.

## 1. Create an account and link your banks

1. Sign up at <https://beta-bridge.simplefin.org/>.
2. Add your banks, cards, and (optionally) brokerage accounts through the bridge's own flow.
3. Not every institution is supported equally well, and some need you to re-authenticate every so often. The bridge tells you when.

## 2. Create a setup token

In the bridge, create a new **app connection** and copy the **setup token**. It is a long base64 string.

**It can be claimed only once.** If you lose it before step 3, create another.

## 3. Claim it (one time)

```bash
python simplefin_sync.py claim <SETUP_TOKEN>
```

This exchanges the token for a permanent **access URL** (it contains a username and password for your bridge account) and saves it to `simplefin_access_url.txt` in your data folder:

| OS | Data folder |
|---|---|
| Windows | `%LOCALAPPDATA%\Finances` |
| macOS / Linux | `~/.local/share/finances` (or `$XDG_DATA_HOME/finances`) |

Set `FINANCES_DATA_DIR` to put it somewhere else. The data folder is deliberately **outside** the repository. Treat the access URL like a password: anyone who has it can read your balances and transactions. If it leaks, revoke the connection in the bridge and make a new one.

## 4. Look at your accounts

```bash
python simplefin_sync.py discover      # 1 request: lists accounts and balances
python simplefin_sync.py accounts      # numbered list with their settings
```

Tell the tool what each account is. The kind decides which rules apply (for example, a "Payment Thank You" on a `credit` account is a card payment, not income):

```bash
python simplefin_sync.py set-account 1 checking
python simplefin_sync.py set-account 2 credit
python simplefin_sync.py set-account 3 savings
python simplefin_sync.py set-account 4 investment --exclude   # keep out of spending entirely
```

Kinds: `checking savings credit loan investment other`. Only `checking` and `credit` count as spending by default; override with `--spending` / `--no-spending`.

## 5. First sync

```bash
python simplefin_sync.py sync 90
```

Ninety days is two requests. History depth varies by bank.

## Rate limits: read this

SimpleFIN allows **24 or fewer requests per day**; going over disables your access token. This tool:

- fetches in 45-day windows, so `sync 90` is 2 requests and the daily job (`sync 7`) is 1;
- keeps its own budget of 10 requests per rolling 24 hours and refuses to go over unless you pass `--force`;
- archives every raw response (compressed) in `raw/` in the data folder, so you can rebuild the database any time with `python simplefin_sync.py replay` without calling the API again.

When developing or experimenting, use `replay` or the fixtures in `tests/`, not real syncs. The bridge's current terms are at <https://beta-bridge.simplefin.org/info/developers>.

## Running it daily

Windows (Task Scheduler, 06:17 every day, with a toast notification if something needs attention):

```powershell
powershell -File tools\schedule_daily.ps1
powershell -File tools\schedule_daily.ps1 -Python C:\path\to\python.exe   # if your env is elsewhere
```

macOS / Linux: run `python simplefin_sync.py daily` from cron or a systemd timer, at a time that is not on the hour. Desktop toasts are Windows-only; elsewhere the alert is still written to `ALERT.txt` in the data folder and shown by `python simplefin_sync.py status`.
