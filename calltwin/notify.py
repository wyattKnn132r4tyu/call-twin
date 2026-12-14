"""After-call push notification via ntfy (free, no account; install the ntfy app and subscribe to your topic).

Why not a text message: sending SMS from a Twilio number to a US phone requires
A2P 10DLC registration, which costs money and paperwork. ntfy is free and instant.
"""

from __future__ import annotations

import httpx
from loguru import logger

from .config import Config


def _ascii_header(s: str) -> str:
    return s.encode("ascii", "replace").decode()[:200]


async def send(cfg: Config, title: str, body: str, *, urgent: bool = False) -> bool:
    if not cfg.ntfy_topic:
        return False
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.post(
                f"{cfg.ntfy_server}/{cfg.ntfy_topic}",
                content=body.encode("utf-8"),
                headers={
                    "Title": _ascii_header(title),
                    "Priority": "urgent" if urgent else "default",
                    "Tags": "rotating_light" if urgent else "telephone_receiver",
                },
            )
            r.raise_for_status()
            return True
    except Exception as e:
        logger.warning(f"notification failed: {e}")
        return False
