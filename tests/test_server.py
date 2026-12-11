"""The phone webhook and audio socket, with the AI swapped for a stub."""

import json

import pytest
from fastapi.testclient import TestClient

from calltwin.aftercall import CallResult
from calltwin.config import Config
from calltwin.server import CallServer
from calltwin.twilio_api import signature

TOKEN = "twilio-auth-token"
PUBLIC = "https://abc.trycloudflare.com"


class FakeBridge:
    enabled = True

    def __init__(self, known=("+15551234567",)):
        self.known = known

    async def lookup(self, phone, timeout=8.0):
        if phone in self.known:
            return {"known": True, "phone": phone, "name": "Mom", "recent": [], "style": {}}
        return {"known": False, "phone": phone, "name": None, "recent": [], "style": {}}

    async def save(self, *a):
        return None


def make(answer="contacts"):
    calls, finished = [], []

    async def run_call(ws, start, pending):
        calls.append((start, pending))
        return CallResult(call_sid=pending.call_sid, caller=pending.caller, started_at=__import__("datetime").datetime.now(),
                          duration_s=1)

    async def finish(cfg, result, bridge):
        finished.append(result)

    cfg = Config(twilio_auth_token=TOKEN, twilio_account_sid="AC1", public_url=PUBLIC, answer=answer)
    srv = CallServer(cfg, bridge=FakeBridge(), run_call=run_call, finish_call=finish)
    return srv, TestClient(srv.app), calls, finished


def post_signed(client, path, params, token=TOKEN):
    return client.post(path, data=params, headers={"X-Twilio-Signature": signature(token, PUBLIC + path, params)})


def session_from(xml: str) -> str:
    import xml.etree.ElementTree as ET

    return ET.fromstring(xml).find("Connect/Stream/Parameter").get("value")


def test_unsigned_or_forged_webhook_is_refused():
    _, client, _, _ = make()
    params = {"CallSid": "CA1", "From": "+15551234567"}
    assert client.post("/twilio/voice", data=params).status_code == 403
    assert post_signed(client, "/twilio/voice", params, token="wrong").status_code == 403


def test_contact_gets_the_ai_stranger_gets_voicemail():
    _, client, _, _ = make()
    r = post_signed(client, "/twilio/voice", {"CallSid": "CA1", "From": "+15551234567"})
    assert r.status_code == 200 and "<Connect>" in r.text and "wss://abc.trycloudflare.com/twilio/stream" in r.text
    r = post_signed(client, "/twilio/voice", {"CallSid": "CA2", "From": "+15550009999"})
    assert "<Record" in r.text and "<Connect>" not in r.text


def test_everyone_mode_answers_strangers():
    _, client, _, _ = make(answer="everyone")
    r = post_signed(client, "/twilio/voice", {"CallSid": "CA2", "From": "+15550009999"})
    assert "<Connect>" in r.text


def stream(client, session, call_sid="CA1"):
    with client.websocket_connect("/twilio/stream") as ws:
        ws.send_text(json.dumps({"event": "connected"}))
        ws.send_text(json.dumps({"event": "start", "start": {"callSid": call_sid, "streamSid": "MZ1",
                                                             "customParameters": {"session": session}}}))
        try:
            ws.receive_text()
        except Exception:
            pass


def test_audio_stream_needs_the_one_time_session_from_the_signed_webhook():
    srv, client, calls, finished = make()
    stream(client, "made-up-session")
    assert calls == []

    r = post_signed(client, "/twilio/voice", {"CallSid": "CA1", "From": "+15551234567"})
    session = session_from(r.text)
    stream(client, session, call_sid="CA-other")  # right code, wrong call
    assert calls == []

    r = post_signed(client, "/twilio/voice", {"CallSid": "CA1", "From": "+15551234567"})
    session = session_from(r.text)
    stream(client, session)
    assert len(calls) == 1
    start, pending = calls[0]
    assert pending.caller.name == "Mom" and pending.caller.phone == "+15551234567"
    stream(client, session)  # can't be reused
    assert len(calls) == 1
    assert srv.busy is False


def test_second_caller_goes_to_voicemail_while_busy():
    srv, client, _, _ = make()
    srv.busy = True
    r = post_signed(client, "/twilio/voice", {"CallSid": "CA3", "From": "+15551234567"})
    assert "<Record" in r.text


def test_second_caller_while_first_is_still_connecting_goes_to_voicemail():
    _, client, _, _ = make()
    r = post_signed(client, "/twilio/voice", {"CallSid": "CA1", "From": "+15551234567"})
    assert "<Connect>" in r.text  # first call handed a session, audio not connected yet
    r = post_signed(client, "/twilio/voice", {"CallSid": "CA2", "From": "+15551234567"})
    assert "<Record" in r.text and "<Connect>" not in r.text


def test_spoofed_caller_id_gets_no_contact_context():
    _, client, _, _ = make()
    r = post_signed(client, "/twilio/voice", {"CallSid": "CA1", "From": "+15551234567", "StirVerstat": "TN-Validation-Failed"})
    assert "<Record" in r.text  # treated as a stranger, so voicemail in contacts mode
    r = post_signed(client, "/twilio/voice", {"CallSid": "CA2", "From": "+15551234567", "StirVerstat": "TN-Validation-Passed-A"})
    assert "<Connect>" in r.text


def test_a_crashed_call_still_gets_recorded():
    srv, client, _, finished = make()

    async def boom(ws, start, pending):
        raise RuntimeError("gpu fell over")

    srv._run_call = boom
    r = post_signed(client, "/twilio/voice", {"CallSid": "CA1", "From": "+15551234567"})
    stream(client, session_from(r.text))
    assert srv.busy is False
    assert len(finished) == 1 and "crashed" in finished[0].transcript[0]["text"]
