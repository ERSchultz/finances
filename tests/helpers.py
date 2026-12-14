import json
from pathlib import Path

import requests

from finances import config

FIXTURE_TEXT = (Path(__file__).parent / "fixtures" / "v2.json").read_text()


class FakeResponse:
    def __init__(self, text, status=200):
        self.text, self.status_code = text, status

    def json(self):
        return json.loads(self.text)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


def fake_bridge(monkeypatch, text=FIXTURE_TEXT, status=200):
    """Replace the network with a canned response. Returns the list of requests made."""
    config.ACCESS_FILE.write_text("https://user:secret@bridge.example/simplefin")
    calls = []

    def get(url, **kwargs):
        calls.append({"url": url, **kwargs})
        return FakeResponse(text, status)

    monkeypatch.setattr(requests, "get", get)
    return calls
