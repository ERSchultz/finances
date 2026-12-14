"""SimpleFIN Bridge client."""
import base64
from urllib.parse import urlsplit, urlunsplit

import requests

from . import archive, config

API_VERSION = "2"
# Error codes that mean data is missing until the user does something.
FATAL_CODES = ("gen.auth", "con.auth", "act.failed")


def claim(setup_token: str) -> None:
    claim_url = base64.b64decode(setup_token).decode()
    # Create the folder first: the token only works once, so fail before using it.
    config.ACCESS_FILE.parent.mkdir(parents=True, exist_ok=True)
    resp = requests.post(claim_url, timeout=30)
    resp.raise_for_status()
    config.ACCESS_FILE.write_text(resp.text.strip())
    print(f"Access URL saved to {config.ACCESS_FILE}. The setup token is now used up.")


def _split_auth(access_url: str):
    parts = urlsplit(access_url)
    base = urlunsplit((parts.scheme, parts.hostname + (f":{parts.port}" if parts.port else ""),
                       parts.path, "", ""))
    return base, (parts.username, parts.password)


def fetch(start: int | None = None, end: int | None = None, balances_only: bool = False) -> dict:
    base, auth = _split_auth(config.ACCESS_FILE.read_text().strip())
    params = {"version": API_VERSION}
    if balances_only:
        params["balances-only"] = 1
    else:
        params.update({"start-date": start, "end-date": end})
    resp = requests.get(f"{base}/accounts", auth=auth, timeout=60, params=params)
    archive.save(params, resp.status_code, resp.text)  # before anything can fail
    resp.raise_for_status()
    data = resp.json()
    for message in error_messages(data):
        print("SimpleFIN:", message)  # always shown, e.g. a bank needing re-authentication
    return data


def error_messages(data: dict) -> list[str]:
    """Every problem in a response: v2 `errlist` objects and `errors` strings (quota warnings)."""
    messages = []
    for e in data.get("errlist", []):
        where = ", ".join(f"{k}={e[k]}" for k in ("conn_id", "account_id") if e.get(k))
        messages.append(f"[{e.get('code')}] {e.get('msg')}" + (f" ({where})" if where else ""))
    messages += [str(e) for e in data.get("errors", [])]
    return messages


def has_fatal_error(data: dict) -> bool:
    return any(str(e.get("code", "")).startswith(FATAL_CODES) for e in data.get("errlist", []))
