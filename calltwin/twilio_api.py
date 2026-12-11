"""The few Twilio things we need, without the big Twilio SDK."""

from __future__ import annotations

import base64
import hashlib
import hmac
from xml.sax.saxutils import escape, quoteattr

import httpx

API = "https://api.twilio.com/2010-04-01"


def signature(auth_token: str, url: str, params: dict[str, str]) -> str:
    """X-Twilio-Signature for a form POST: HMAC-SHA1(url + sorted key+value pairs), base64."""
    data = url + "".join(k + params[k] for k in sorted(params))
    return base64.b64encode(hmac.new(auth_token.encode(), data.encode(), hashlib.sha1).digest()).decode()


def signature_ok(auth_token: str, url: str, params: dict[str, str], header: str | None) -> bool:
    if not auth_token or not header:
        return False
    return hmac.compare_digest(signature(auth_token, url, params), header)


def connect_stream_twiml(ws_url: str, session: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?><Response><Connect>'
        f"<Stream url={quoteattr(ws_url)}><Parameter name=\"session\" value={quoteattr(session)}/></Stream>"
        "</Connect></Response>"
    )


def voicemail_twiml(*, greeting_url: str | None, greeting_text: str, recording_callback: str, after_url: str) -> str:
    hello = f"<Play>{escape(greeting_url)}</Play>" if greeting_url else f"<Say>{escape(greeting_text)}</Say>"
    return (
        '<?xml version="1.0" encoding="UTF-8"?><Response>'
        f"{hello}"
        f'<Record maxLength="180" timeout="5" playBeep="true" trim="trim-silence" action={quoteattr(after_url)} '
        f'recordingStatusCallback={quoteattr(recording_callback)} recordingStatusCallbackEvent="completed"/>'
        "<Hangup/></Response>"
    )


HANGUP_TWIML = '<?xml version="1.0" encoding="UTF-8"?><Response><Hangup/></Response>'


class Twilio:
    def __init__(self, account_sid: str, auth_token: str):
        self.sid = account_sid
        self.auth = (account_sid, auth_token)

    async def point_number_at(self, number: str, voice_url: str) -> None:
        """Set the number's 'A call comes in' webhook (used with quick tunnels, whose URL changes each start)."""
        async with httpx.AsyncClient(auth=self.auth, timeout=20) as c:
            r = await c.get(f"{API}/Accounts/{self.sid}/IncomingPhoneNumbers.json", params={"PhoneNumber": number})
            r.raise_for_status()
            nums = r.json().get("incoming_phone_numbers", [])
            if not nums:
                raise RuntimeError(f"{number} isn't a number on this Twilio account")
            r = await c.post(
                f"{API}/Accounts/{self.sid}/IncomingPhoneNumbers/{nums[0]['sid']}.json",
                data={"VoiceUrl": voice_url, "VoiceMethod": "POST"},
            )
            r.raise_for_status()

    async def download_recording(self, recording_url: str) -> bytes:
        async with httpx.AsyncClient(auth=self.auth, timeout=60, follow_redirects=True) as c:
            r = await c.get(recording_url + ".wav")
            r.raise_for_status()
            return r.content

    async def delete_recording(self, recording_sid: str) -> None:
        async with httpx.AsyncClient(auth=self.auth, timeout=20) as c:
            r = await c.delete(f"{API}/Accounts/{self.sid}/Recordings/{recording_sid}.json")
            if r.status_code not in (204, 404):
                r.raise_for_status()
