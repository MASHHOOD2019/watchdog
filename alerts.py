"""Alert delivery for Watchdog: Telegram bot messages and SMTP email.

Both channels are optional and configured through config.json. When neither
is configured (or dry_run is on), messages are written to the log instead of
being sent, which makes local testing safe.
"""

import json
import logging
import smtplib
import urllib.parse
import urllib.request
from email.message import EmailMessage

log = logging.getLogger("watchdog.alerts")


class Alerter:
    def __init__(self, config: dict, dry_run: bool = False):
        self.dry_run = dry_run
        tg = config.get("telegram", {}) or {}
        self.tg_token = tg.get("bot_token", "")
        self.tg_chat_id = tg.get("chat_id", "")
        mail = config.get("email", {}) or {}
        self.smtp_host = mail.get("smtp_host", "")
        self.smtp_port = int(mail.get("smtp_port", 587) or 587)
        self.smtp_user = mail.get("username", "")
        self.smtp_pass = mail.get("password", "")
        self.mail_from = mail.get("from", self.smtp_user)
        self.mail_to = mail.get("to", "")

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.tg_token and self.tg_chat_id)

    @property
    def email_enabled(self) -> bool:
        return bool(self.smtp_host and self.mail_to)

    def send(self, subject: str, body: str) -> None:
        """Send an alert through every configured channel."""
        if self.dry_run or (not self.telegram_enabled and not self.email_enabled):
            log.info("[dry-run] ALERT %s: %s", subject, body)
            return
        if self.telegram_enabled:
            self._send_telegram(f"{subject}\n{body}")
        if self.email_enabled:
            self._send_email(subject, body)

    def _send_telegram(self, text: str) -> None:
        try:
            data = urllib.parse.urlencode(
                {"chat_id": self.tg_chat_id, "text": text}
            ).encode()
            req = urllib.request.Request(
                f"https://api.telegram.org/bot{self.tg_token}/sendMessage",
                data=data,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                if resp.status != 200:
                    log.warning("Telegram API returned HTTP %s", resp.status)
        except Exception as exc:  # never let alerting break the checker
            log.warning("Telegram alert failed: %s", exc)

    def _send_email(self, subject: str, body: str) -> None:
        try:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = self.mail_from
            msg["To"] = self.mail_to
            msg.set_content(body)
            with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=20) as smtp:
                smtp.starttls()
                if self.smtp_user:
                    smtp.login(self.smtp_user, self.smtp_pass)
                smtp.send_message(msg)
        except Exception as exc:  # never let alerting break the checker
            log.warning("Email alert failed: %s", exc)


def load_config(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as exc:
        log.error("Invalid JSON in %s: %s", path, exc)
        return {}
