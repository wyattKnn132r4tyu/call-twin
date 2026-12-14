"""The phone side. Twilio calls this PC when someone calls your Twilio number
(which your carrier forwards unanswered calls to).

    POST /twilio/voice      Twilio asks "what do I do with this call?" (signed by Twilio)
    WS   /twilio/stream     the live call audio, both ways
    POST /twilio/voicemail  Twilio says a voicemail recording is ready (signed)
    POST /twilio/after-record   end of voicemail -> hang up
    GET  /greeting.wav      your voicemail greeting, in your cloned voice
    GET  /health

Security: every Twilio webhook must carry a valid X-Twilio-Signature. The audio
websocket only accepts a one-time session code that /twilio/voice handed to
Twilio less than a minute earlier, and the caller's number comes from that
signed webhook, never from the websocket. So nobody who finds the URL can talk
to the AI, pretend to be one of your contacts, or run up your API bill.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import io
import json
import secrets
import time
import wave
from dataclasses import dataclass, field

from fastapi import FastAPI, Request, Response, WebSocket
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from loguru import logger

from .aftercall import CallResult, finish
from .config import DATA, Config
from .persona import Caller
from .textbridge import TextBridge
from .twilio_api import HANGUP_TWIML, Twilio, connect_stream_twiml, signature_ok, voicemail_twiml

SESSION_TTL_S = 60
GREETING_FILE = DATA / "greeting.wav"


@dataclass
class Pending:
    call_sid: str
    caller: Caller
    created: float = field(default_factory=time.monotonic)


class CallServer:
    def __init__(self, cfg: Config, *, bridge: TextBridge | None = None, run_call=None, finish_call=None):
        self.cfg = cfg
        self.public_url = cfg.public_url  # may be filled in later by the tunnel
        self.bridge = bridge or TextBridge(cfg)
        self.twilio = Twilio(cfg.twilio_account_sid, cfg.twilio_auth_token)
        self.sessions: dict[str, Pending] = {}
        self.voicemail_callers: dict[str, Caller] = {}
        self.busy = False  # one AI call at a time: one GPU
        self._tasks: set[asyncio.Task] = set()
        self._run_call = run_call  # injectable for tests
        self._finish = finish_call or finish
        self.app = self._build()

    # ---- helpers ---------------------------------------------------------

    def _spawn(self, coro):
        """create_task, but keep a reference: asyncio only holds weak ones, so an unreferenced
        after-call task (summary, save, notification) can be garbage-collected mid-way."""
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def _url(self, path: str) -> str:
        return f"{self.public_url}{path}"

    async def _signed_form(self, request: Request, path: str) -> dict[str, str] | None:
        form = {k: str(v) for k, v in (await request.form()).items()}
        url = self._url(path) + (f"?{request.url.query}" if request.url.query else "")
        if not signature_ok(self.cfg.twilio_auth_token, url, form, request.headers.get("x-twilio-signature")):
            logger.warning(f"Rejected unsigned/forged request to {path}")
            return None
        return form

    def _voicemail(self) -> str:
        greeting = self._url("/greeting.wav") if GREETING_FILE.exists() else None
        return voicemail_twiml(
            greeting_url=greeting,
            greeting_text=f"Hi, you've reached {self.cfg.owner_name}. Leave a message after the beep.",
            recording_callback=self._url("/twilio/voicemail"),
            after_url=self._url("/twilio/after-record"),
        )

    def _reserved(self) -> bool:
        """A call was handed a session and its audio stream hasn't connected yet."""
        self._gc_sessions()
        return bool(self.sessions)

    def _gc_sessions(self):
        now = time.monotonic()
        for k in [k for k, p in self.sessions.items() if now - p.created > SESSION_TTL_S]:
            del self.sessions[k]

    # ---- routes ----------------------------------------------------------

    def _build(self) -> FastAPI:
        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        xml = lambda body: Response(content=body, media_type="application/xml")  # noqa: E731

        @app.get("/health")
        async def health():
            return {"ok": True, "busy": self.busy}

        @app.get("/greeting.wav")
        async def greeting():
            if not GREETING_FILE.exists():
                return PlainTextResponse("no greeting", status_code=404)
            return FileResponse(GREETING_FILE, media_type="audio/wav")

        @app.post("/twilio/voice")
        async def voice(request: Request):
            form = await self._signed_form(request, "/twilio/voice")
            if form is None:
                return PlainTextResponse("forbidden", status_code=403)
            call_sid, number = form.get("CallSid", ""), form.get("From") or None
            # Caller ID is easy to fake. If the carrier's STIR/SHAKEN check says this number
            # was spoofed, don't hand the AI that contact's name and recent texts.
            verstat = form.get("StirVerstat", "")
            if "Failed" in verstat:
                logger.warning(f"Caller ID failed verification ({verstat}); treating as unknown")
                caller = Caller(phone=number)
            else:
                caller = Caller.from_lookup(number, await self.bridge.lookup(number))
            logger.info(f"Incoming call from {caller.label} (known={caller.known})")

            if self.cfg.answer == "contacts" and not caller.known:
                reason = "not in contacts"
            elif self.busy or self._reserved():
                # _reserved: a second call that rings while the first is still connecting
                # would get a session too, then be hung up on at the websocket. Voicemail instead.
                reason = "already on another call"
            else:
                reason = None
            if reason:
                logger.info(f"Sending to voicemail: {reason}")
                self.voicemail_callers[call_sid] = caller
                # Callers who hang up before the beep never get a recording callback; don't keep them forever.
                while len(self.voicemail_callers) > 200:
                    self.voicemail_callers.pop(next(iter(self.voicemail_callers)))
                return xml(self._voicemail())

            self._gc_sessions()
            session = secrets.token_urlsafe(24)
            self.sessions[session] = Pending(call_sid=call_sid, caller=caller)
            ws_url = self._url("/twilio/stream").replace("https://", "wss://", 1)
            return xml(connect_stream_twiml(ws_url, session))

        @app.post("/twilio/after-record")
        async def after_record(request: Request):
            if await self._signed_form(request, "/twilio/after-record") is None:
                return PlainTextResponse("forbidden", status_code=403)
            return xml(HANGUP_TWIML)

        @app.post("/twilio/voicemail")
        async def voicemail_ready(request: Request):
            form = await self._signed_form(request, "/twilio/voicemail")
            if form is None:
                return PlainTextResponse("forbidden", status_code=403)
            if form.get("RecordingStatus", "completed") == "completed" and form.get("RecordingUrl"):
                self._spawn(self._handle_voicemail(form))
            return JSONResponse({"ok": True})

        @app.websocket("/twilio/stream")
        async def stream(ws: WebSocket):
            await ws.accept()
            start = await self._read_start(ws)
            pending = None
            if start:
                session = (start.get("customParameters") or {}).get("session", "")
                pending = self.sessions.pop(session, None)
                if pending and (time.monotonic() - pending.created > SESSION_TTL_S or pending.call_sid != start.get("callSid")):
                    pending = None
            if not pending or self.busy:
                logger.warning("Rejected an audio stream without a valid session")
                await ws.close(code=1008)
                return
            self.busy = True
            result = None
            try:
                result = await self._run_phone_call(ws, start, pending)
            except Exception as e:
                # Still leave a record: who called and that the AI broke, so a missed
                # call from Mom isn't silently lost.
                logger.exception(f"call pipeline crashed: {e}")
                result = CallResult(
                    call_sid=pending.call_sid,
                    caller=pending.caller,
                    started_at=dt.datetime.now(dt.timezone.utc),
                    duration_s=0,
                    transcript=[{"who": "me", "text": f"(the AI crashed during this call: {type(e).__name__})"}],
                )
            finally:
                self.busy = False
                try:
                    await ws.close()
                except Exception:
                    pass  # usually already closed by the pipeline or Twilio
            self._spawn(self._finish(self.cfg, result, self.bridge))

        return app

    async def _read_start(self, ws: WebSocket) -> dict | None:
        """Twilio sends 'connected' then 'start'. Give it 10 s."""
        try:
            for _ in range(3):
                msg = json.loads(await asyncio.wait_for(ws.receive_text(), timeout=10))
                if msg.get("event") == "start":
                    return msg.get("start") or {}
        except Exception:
            return None
        return None

    async def _run_phone_call(self, ws: WebSocket, start: dict, pending: Pending) -> CallResult:
        if self._run_call:
            return await self._run_call(ws, start, pending)
        from pipecat.serializers.twilio import TwilioFrameSerializer
        from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams, FastAPIWebsocketTransport

        from .bot import run_call

        transport = FastAPIWebsocketTransport(
            websocket=ws,
            params=FastAPIWebsocketParams(
                audio_in_enabled=True,
                audio_out_enabled=True,
                add_wav_header=False,
                serializer=TwilioFrameSerializer(
                    stream_sid=start["streamSid"],
                    call_sid=start["callSid"],
                    account_sid=self.cfg.twilio_account_sid,
                    auth_token=self.cfg.twilio_auth_token,
                ),
            ),
        )
        return await run_call(self.cfg, transport, pending.caller, pending.call_sid)

    async def _handle_voicemail(self, form: dict[str, str]):
        call_sid = form.get("CallSid", "")
        caller = self.voicemail_callers.pop(call_sid, None) or Caller()
        try:
            wav_bytes = await self.twilio.download_recording(form["RecordingUrl"])
            with wave.open(io.BytesIO(wav_bytes)) as w:
                rate, channels, pcm = w.getframerate(), w.getnchannels(), w.readframes(w.getnframes())
            path = DATA / "tmp" / f"{call_sid}.wav"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(wav_bytes)
            from .ears import transcribe_file

            text = await asyncio.to_thread(transcribe_file, self.cfg, path)
            path.unlink(missing_ok=True)
            duration = float(form.get("RecordingDuration") or 0)
            result = CallResult(
                call_sid=call_sid,
                caller=caller,
                started_at=dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=duration),
                duration_s=duration,
                handled_by="voicemail",
                transcript=[{"who": "caller", "text": text}] if text else [],
                audio_pcm=pcm,
                audio_rate=rate,
                audio_channels=channels,
            )
            await self._finish(self.cfg, result, self.bridge)
            # Ours now (encrypted in Supabase + local copy); don't leave it sitting at Twilio.
            await self.twilio.delete_recording(form.get("RecordingSid", ""))
        except Exception as e:
            logger.exception(f"voicemail handling failed: {e}")


def make_greeting(cfg: Config) -> None:
    """Record the voicemail greeting in your cloned voice, once."""
    if GREETING_FILE.exists():
        return
    from .voices import render_greeting

    out = render_greeting(cfg, f"Hey, it's {cfg.owner_name}. I can't pick up right now. Leave a message and I'll get back to you.")
    if out is None:
        return
    import numpy as np

    audio, rate = out
    GREETING_FILE.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(GREETING_FILE), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    logger.info(f"Made voicemail greeting {GREETING_FILE}")
