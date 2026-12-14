"""Tell the user something needs attention: a Windows toast, plus a file that stays until fixed."""
import os
import subprocess

from . import config

TOAST = r"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
$t = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$n = $t.GetElementsByTagName('text')
$n.Item(0).AppendChild($t.CreateTextNode($env:FIN_TITLE)) | Out-Null
$n.Item(1).AppendChild($t.CreateTextNode($env:FIN_BODY)) | Out-Null
$id = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id).Show([Windows.UI.Notifications.ToastNotification]::new($t))
"""


def alert_file():
    return config.DATA_DIR / "ALERT.txt"


def raise_alert(title: str, body: str) -> None:
    alert_file().write_text(f"{title}\n{body}\n", encoding="utf-8")
    try:  # a missing toast must never hide the real problem
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", TOAST],
                       env={**os.environ, "FIN_TITLE": title, "FIN_BODY": body[:240]},
                       timeout=30, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        pass


def clear_alert() -> None:
    alert_file().unlink(missing_ok=True)


def current_alert() -> str | None:
    return alert_file().read_text(encoding="utf-8").strip() if alert_file().exists() else None
