"""Your cloned voice as a Pipecat TTS service, using faster-qwen3-tts.

The model is loaded once per process (it takes ~20 s and several GB of GPU
memory) and shared by every call. Each sentence the brain produces is streamed
back in small chunks so the caller hears the start of it while the rest is
still being generated.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncGenerator, AsyncIterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from loguru import logger

from pipecat.frames.frames import ErrorFrame, Frame
from pipecat.services.settings import TTSSettings
from pipecat.services.tts_service import TTSService


def max_seconds_for(text: str) -> float:
    """Generous ceiling on how long `text` should take to say (~15 chars/s normal speech)."""
    return 3.0 + len(text) / 6.0


class QwenVoice:
    """The loaded model plus your reference clip. One per process."""

    _instance: "QwenVoice | None" = None
    _lock = threading.Lock()

    def __init__(self, model_name: str, ref_audio: Path, ref_text: str, chunk_size: int = 4):
        from faster_qwen3_tts import FasterQwen3TTS

        logger.info(f"Loading voice model {model_name} (first time downloads several GB)...")
        self.model = FasterQwen3TTS.from_pretrained(model_name)
        self.model.warmup(prefill_len=100)
        self.ref_audio = str(ref_audio)
        self.ref_text = ref_text
        self.chunk_size = chunk_size
        # One generation at a time on the GPU.
        self.gpu = threading.Lock()
        # Process the reference clip now, so the first real sentence isn't slow.
        for _ in self.stream("Okay."):
            pass
        logger.info("Voice model ready")

    @classmethod
    def get(cls, model_name: str, ref_audio: Path, ref_text: str, chunk_size: int = 4) -> "QwenVoice":
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls(model_name, ref_audio, ref_text, chunk_size)
            return cls._instance

    def stream(self, text: str):
        """Yields (float32 mono chunk, sample_rate). Blocking; run in a thread.

        Stops early if the model runs away (keeps talking far past the text;
        seen in the voice test: "Hey, what's up?" ran 38 s)."""
        limit_s = max_seconds_for(text)
        with self.gpu:
            gen = self.model.generate_voice_clone_streaming(
                text=text,
                language="English",
                ref_audio=self.ref_audio,
                ref_text=self.ref_text,
                chunk_size=self.chunk_size,
            )
            produced = 0.0
            try:
                for chunk, sr, _timing in gen:
                    audio = np.asarray(chunk, dtype=np.float32).reshape(-1)
                    yield audio, sr
                    produced += len(audio) / sr
                    if produced > limit_s:
                        logger.warning(f"Voice ran on past {limit_s:.0f}s for {len(text)} chars; cut it off")
                        break
            finally:
                gen.close()

    def render(self, text: str) -> tuple[np.ndarray, int]:
        """Whole clip at once (for the voicemail greeting)."""
        parts, rate = [], 24000
        for chunk, sr in self.stream(text):
            parts.append(chunk)
            rate = sr
        return (np.concatenate(parts) if parts else np.zeros(1, np.float32)), rate


def float_to_pcm16(chunk: np.ndarray) -> bytes:
    return (np.clip(chunk, -1.0, 1.0) * 32767).astype("<i2").tobytes()


@dataclass
class QwenCloneSettings(TTSSettings):
    pass


class QwenCloneTTSService(TTSService):
    """Pipecat TTS service backed by a shared QwenVoice."""

    Settings = QwenCloneSettings
    _settings: Settings

    def __init__(self, *, voice: QwenVoice, **kwargs):
        super().__init__(
            push_start_frame=True,
            push_stop_frames=True,
            settings=self.Settings(model=None, voice="clone", language=None),
            **kwargs,
        )
        self._voice = voice

    def can_generate_metrics(self) -> bool:
        return True

    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame, None]:
        text = text.strip()
        if not text:
            return

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue()
        stop = threading.Event()

        def produce():
            gen = self._voice.stream(text)
            try:
                for chunk, _sr in gen:
                    if stop.is_set():  # caller interrupted; stop using the GPU
                        break
                    loop.call_soon_threadsafe(queue.put_nowait, float_to_pcm16(chunk))
            except Exception as e:  # surfaced as an ErrorFrame below
                loop.call_soon_threadsafe(queue.put_nowait, e)
            finally:
                gen.close()  # releases the GPU lock right away
                loop.call_soon_threadsafe(queue.put_nowait, None)

        async def chunks() -> AsyncIterator[bytes]:
            while True:
                item = await queue.get()
                if item is None:
                    return
                if isinstance(item, Exception):
                    raise item
                yield item

        worker = loop.run_in_executor(None, produce)
        try:
            await self.start_tts_usage_metrics(text)
            # Qwen3-TTS outputs 24 kHz; Pipecat resamples to the phone's 8 kHz.
            async for frame in self._stream_audio_frames_from_iterator(chunks(), in_sample_rate=24000, context_id=context_id):
                await self.stop_ttfb_metrics()
                yield frame
        except Exception as e:
            logger.error(f"voice failed: {e}")
            yield ErrorFrame(error=f"voice failed: {e}")
        finally:
            stop.set()
            await self.stop_ttfb_metrics()
            # Let the thread notice and release the GPU before the next sentence.
            try:
                await asyncio.wait_for(asyncio.shield(worker), timeout=5)
            except Exception:
                pass
