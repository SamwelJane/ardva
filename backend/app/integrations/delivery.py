"""Delivery of the outbox: webhooks (HTTPS POST signed with HMAC-SHA256), email (SMTP) and SMS (an HTTP
gateway). Each sender raises on failure; the worker retries with growing waits and gives up after the last.

Webhook requests carry
  X-Ardva-Event       the event, e.g. deviation.closed
  X-Ardva-Delivery    the outbox id (the same on every retry, so a receiver can drop repeats)
  X-Ardva-Timestamp   seconds since 1970 (UTC)
  X-Ardva-Signature   sha256=<hex HMAC-SHA256 of "<timestamp>.<body>" with the webhook's secret>
A receiver recomputes the signature and refuses requests older than five minutes.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import smtplib
import time
import urllib.request
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

RETRY_MINUTES = (1, 5, 30, 120, 360)  # after the sixth failed attempt the message is abandoned ("dead")
TIMEOUT_SECONDS = 10

EVENT_TEXT = {
    "deviation.reported": "Deviation {number} was reported",
    "deviation.critical": "Deviation {number} was classified critical",
    "deviation.closed": "Deviation {number} was closed",
    "batch.released": "Batch {number} was released",
    "batch.rejected": "Batch {number} was rejected",
    "excursion.action": "Monitoring point {point} reached its action limit",
    "asset.breakdown": "GMP-critical asset {asset} broke down ({number})",
    "calibration.failed": "GMP-critical asset {asset} was found out of tolerance ({number})",
    "training.overdue": "{number} training assignments are overdue",
    "approval.overdue": "{number} is waiting for a signature past its date",
    "training.need_raised": "Training need {number} was raised and waits for a decision",
    "report.approved": "Report {number} was approved",
    "test": "Test message",
}


def signature(secret: str, timestamp: int, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


def text_for(event: str, payload: dict, company: str) -> str:
    words = EVENT_TEXT.get(event, event).format(number=payload.get("number", ""), point=payload.get("point", ""), asset=payload.get("asset", ""))
    return f"{company}: {words}. Open Ardva Solutions for the details."


class Sender(Protocol):
    def webhook(self, url: str, headers: dict[str, str], body: bytes) -> None: ...
    def email(self, to: str, subject: str, text: str) -> None: ...
    def sms(self, to: str, text: str) -> None: ...


@dataclass
class NetworkSender:
    """The real transports. Unset settings make that channel fail with a clear reason (kept on the message)."""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = ""
    sms_url: str = ""
    sms_token: str = ""

    def webhook(self, url: str, headers: dict[str, str], body: bytes) -> None:
        if not url.startswith("https://"):
            raise ValueError("webhooks are sent over HTTPS only")
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", **headers}, method="POST")
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:  # noqa: S310 (https only, checked above)
            if resp.status >= 300:
                raise RuntimeError(f"the endpoint answered {resp.status}")

    def email(self, to: str, subject: str, text: str) -> None:
        if not (self.smtp_host and self.mail_from):
            raise RuntimeError("email is not set up (ARDVA_SMTP_HOST, ARDVA_MAIL_FROM)")
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.mail_from, to, subject
        msg.set_content(text)
        with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=TIMEOUT_SECONDS) as s:
            s.starttls()
            if self.smtp_user:
                s.login(self.smtp_user, self.smtp_password)
            s.send_message(msg)

    def sms(self, to: str, text: str) -> None:
        if not (self.sms_url.startswith("https://") and self.sms_token):
            raise RuntimeError("SMS is not set up (ARDVA_SMS_URL over HTTPS, ARDVA_SMS_TOKEN)")
        body = json.dumps({"to": to, "text": text[:300]}).encode()
        req = urllib.request.Request(self.sms_url, data=body, method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.sms_token}"})
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:  # noqa: S310
            if resp.status >= 300:
                raise RuntimeError(f"the SMS gateway answered {resp.status}")


def webhook_request(secret: str, delivery_id: str, event: str, payload: dict, now: float | None = None) -> tuple[dict[str, str], bytes]:
    body = json.dumps({"event": event, "delivery": delivery_id, "data": payload}, sort_keys=True, default=str).encode()
    ts = int(now if now is not None else time.time())
    return {"X-Ardva-Event": event, "X-Ardva-Delivery": delivery_id, "X-Ardva-Timestamp": str(ts),
            "X-Ardva-Signature": signature(secret, ts, body)}, body
