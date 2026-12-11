"""Sends alerts to Telegram. Without a token it only logs, so local runs need no setup."""

from __future__ import annotations

import logging
from typing import Protocol

import requests

log = logging.getLogger(__name__)


class Alerter(Protocol):
    def send(self, caption: str, photo_jpeg: bytes) -> None: ...


class TelegramAlerter:
    def __init__(self, token: str, chat_id: str, session: requests.Session | None = None):
        self._url = f"https://api.telegram.org/bot{token}/sendPhoto"
        self._chat_id = chat_id
        self._session = session or requests.Session()

    def send(self, caption: str, photo_jpeg: bytes) -> None:
        resp = self._session.post(
            self._url,
            data={"chat_id": self._chat_id, "caption": caption[:1024]},  # Telegram caption limit
            files={"photo": ("alert.jpg", photo_jpeg, "image/jpeg")},
            timeout=15,
        )
        # A failed alert must raise: the SQS message is then retried instead of lost.
        resp.raise_for_status()


class LogAlerter:
    def send(self, caption: str, photo_jpeg: bytes) -> None:
        log.info("ALERT (Telegram not configured): %s", caption.replace("\n", " | "))


def build_alerter(token: str | None, chat_id: str | None) -> Alerter:
    if token and chat_id:
        return TelegramAlerter(token, chat_id)
    log.warning("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set: alerts will only be logged")
    return LogAlerter()
