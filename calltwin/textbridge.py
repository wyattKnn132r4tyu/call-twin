"""Talks to the `calls` function in your text-bridge Supabase project."""

from __future__ import annotations

import asyncio
import base64

import httpx
from loguru import logger

from .config import Config


class TextBridge:
    def __init__(self, cfg: Config):
        self.url = cfg.text_bridge_url
        self.token = cfg.text_bridge_token
        self.enabled = bool(self.url and self.token)

    def _headers(self):
        return {"authorization": f"Bearer {self.token}"}

    async def lookup(self, phone: str | None, timeout: float = 8.0) -> dict | None:
        """Who's calling. None if text-bridge is off, slow or down; the call still gets answered.

        8 s, not 2-3: a cold Supabase Edge Function can take a few seconds to boot, and
        with CT_ANSWER=contacts a timed-out lookup sends a real contact to voicemail.
        Twilio waits 15 s for the webhook, so this still leaves plenty of room."""
        if not self.enabled or not phone:
            return None
        try:
            async with httpx.AsyncClient(timeout=timeout) as c:
                r = await c.post(f"{self.url}/lookup", json={"phone": phone}, headers=self._headers())
                r.raise_for_status()
                return r.json()
        except Exception as e:
            logger.warning(f"text-bridge lookup failed, answering without context: {e}")
            return None

    async def save(self, payload: dict, recording: bytes | None, mime: str | None) -> dict | None:
        if not self.enabled:
            return None
        body = dict(payload)
        if recording:
            body["recording_b64"] = base64.b64encode(recording).decode()
            body["recording_mime"] = mime
        for attempt in range(4):
            if attempt:
                # Back off (5 s, 20 s, 60 s): a sleeping or redeploying Edge Function needs a moment,
                # and three instant retries just failed three times in a row.
                await asyncio.sleep((5, 20, 60)[attempt - 1])
            try:
                async with httpx.AsyncClient(timeout=60) as c:
                    r = await c.post(f"{self.url}/save", json=body, headers=self._headers())
                if r.status_code < 500:
                    r.raise_for_status()
                    return r.json()
                logger.warning(f"text-bridge save attempt {attempt + 1} got {r.status_code}")
            except httpx.HTTPStatusError as e:
                logger.error(f"text-bridge refused the call: {e.response.status_code} {e.response.text[:200]}")
                return None
            except Exception as e:
                logger.warning(f"text-bridge save attempt {attempt + 1} failed: {e}")
        logger.error("text-bridge save gave up; the call is only in the local copy (data/calls)")
        return None
