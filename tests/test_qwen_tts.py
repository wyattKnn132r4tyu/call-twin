"""The cloned-voice service streams audio frames and stops the GPU work when interrupted. Fake model, no GPU."""

import asyncio
import threading

import numpy as np
import pytest

pytest.importorskip("pipecat")
from pipecat.frames.frames import TTSAudioRawFrame  # noqa: E402

from calltwin.qwen_tts import QwenCloneTTSService, float_to_pcm16  # noqa: E402


class FakeVoice:
    def __init__(self, chunks=5):
        self.chunks = chunks
        self.gpu = threading.Lock()
        self.produced = 0

    def stream(self, text):
        with self.gpu:
            for _ in range(self.chunks):
                self.produced += 1
                yield np.full(2400, 0.1, np.float32), 24000  # 0.1 s each


def test_pcm_conversion_clips():
    assert float_to_pcm16(np.array([2.0, -2.0, 0.0], np.float32)) == np.array([32767, -32767, 0], "<i2").tobytes()



def test_streams_audio_and_releases_gpu():
    async def go():
        voice = FakeVoice()
        svc = QwenCloneTTSService(voice=voice)
        svc._sample_rate = 24000
        out = []
        async for f in svc.run_tts("hello there", "ctx-1"):
            out.append(f)
        audio = [f for f in out if isinstance(f, TTSAudioRawFrame)]
        assert voice.produced == 5
        assert sum(len(f.audio) for f in audio) >= 5 * 2400 * 2 * 0.9
        assert not voice.gpu.locked()

    asyncio.run(go())


def test_interruption_stops_generation_early():
    async def go():
        voice = FakeVoice(chunks=1000)
        svc = QwenCloneTTSService(voice=voice)
        svc._sample_rate = 24000
        gen = svc.run_tts("a very long sentence", "ctx-2")
        await gen.__anext__()
        await gen.aclose()  # what Pipecat does when the caller talks over it
        await asyncio.sleep(0.2)
        assert voice.produced < 1000
        assert not voice.gpu.locked()

    asyncio.run(go())


def test_runaway_voice_is_cut_off():
    import numpy as np
    from calltwin import qwen_tts

    class Forever:
        def generate_voice_clone_streaming(self, **kw):
            while True:
                yield np.zeros(24000, np.float32), 24000, None

    v = qwen_tts.QwenVoice.__new__(qwen_tts.QwenVoice)
    import threading
    v.gpu = threading.Lock()
    v.model = Forever()
    v.ref_audio, v.ref_text, v.chunk_size = "r.wav", "hi", 4
    total = sum(len(c) / sr for c, sr in v.stream("Hey, what's up?"))
    assert total <= qwen_tts.max_seconds_for("Hey, what's up?") + 1
    assert not v.gpu.locked()


def test_elevenlabs_engine_builds_and_checks_keys():
    from calltwin.config import Config
    from calltwin.voices import make_tts

    cfg = Config(voice_engine="elevenlabs", anthropic_api_key="x", answer="everyone")
    probs = " ".join(cfg.problems(phone=False))
    assert "ELEVENLABS_API_KEY" in probs and "ELEVENLABS_VOICE_ID" in probs
    cfg.elevenlabs_api_key, cfg.elevenlabs_voice_id = "k", "voice123"
    assert cfg.problems(phone=False) == []
    tts = make_tts(cfg)
    assert type(tts).__name__ == "ElevenLabsTTSService"


def test_elevenlabs_greeting(monkeypatch):
    import httpx
    import numpy as np
    from calltwin.config import Config
    from calltwin.voices import render_greeting

    seen = {}

    def fake_post(url, **kw):
        seen["url"], seen["kw"] = url, kw
        return httpx.Response(200, content=(np.ones(2400, "<i2") * 1000).tobytes(),
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    cfg = Config(voice_engine="elevenlabs", elevenlabs_api_key="k", elevenlabs_voice_id="v1")
    audio, rate = render_greeting(cfg, "Hey")
    assert rate == 24000 and len(audio) == 2400 and seen["url"].endswith("/v1/text-to-speech/v1")
    assert seen["kw"]["params"]["output_format"] == "pcm_24000"


def test_elevenlabs_knobs_pass_through():
    from calltwin.config import Config
    from calltwin.voices import _elevenlabs_knobs, make_tts

    cfg = Config(voice_engine="elevenlabs", elevenlabs_api_key="k", elevenlabs_voice_id="v",
                 elevenlabs_stability=0.35, elevenlabs_speed=1.05)
    assert _elevenlabs_knobs(cfg) == {"stability": 0.35, "speed": 1.05}
    make_tts(cfg)
