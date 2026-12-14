"""Pick the voice engine. Swap engines with CT_VOICE in .env; nothing else changes.

    qwen    your cloned voice on the GPU (default; what milestone 1 tests)
    elevenlabs  your ElevenLabs clone (cloud; needs ELEVENLABS_API_KEY + ELEVENLABS_VOICE_ID).
            Uses about 1 credit per character the AI says.
    pocket  Kyutai Pocket TTS on the CPU, cloned from the same clip. Lower quality,
            but works with no GPU. Needs: pip install "pipecat-ai[pocket-tts]"

To add another engine (e.g. CosyVoice if it wins the voice test), add a branch
to make_tts() that returns any Pipecat TTSService.
"""

from __future__ import annotations

from loguru import logger

from .config import Config


def preload(cfg: Config) -> None:
    """Load the heavy model once at startup so the first call isn't slow."""
    if cfg.voice_engine == "qwen":
        from .qwen_tts import QwenVoice

        QwenVoice.get(cfg.voice_model, cfg.voice_ref_audio, cfg.voice_ref_text, cfg.voice_chunk_size)


def make_tts(cfg: Config):
    if cfg.voice_engine == "qwen":
        from .qwen_tts import QwenCloneTTSService, QwenVoice

        voice = QwenVoice.get(cfg.voice_model, cfg.voice_ref_audio, cfg.voice_ref_text, cfg.voice_chunk_size)
        return QwenCloneTTSService(voice=voice)
    if cfg.voice_engine == "elevenlabs":
        from pipecat.services.elevenlabs.tts import ElevenLabsTTSService

        return ElevenLabsTTSService(
            api_key=cfg.elevenlabs_api_key,
            settings=ElevenLabsTTSService.Settings(
                voice=cfg.elevenlabs_voice_id, model=cfg.elevenlabs_model, **_elevenlabs_knobs(cfg)
            ),
        )
    if cfg.voice_engine == "pocket":
        from pipecat.services.pocket_tts.tts import PocketTTSService

        return PocketTTSService(settings=PocketTTSService.Settings(voice=str(cfg.voice_ref_audio)))
    raise ValueError(f"Unknown CT_VOICE '{cfg.voice_engine}'. Use qwen, elevenlabs or pocket.")


def render_greeting(cfg: Config, text: str):
    """(float32 audio, sample_rate) of `text` in your voice, or None if the engine can't do it offline."""
    if cfg.voice_engine == "elevenlabs":
        return _elevenlabs_render(cfg, text)
    if cfg.voice_engine != "qwen":
        return None
    try:
        from .qwen_tts import QwenVoice

        return QwenVoice.get(cfg.voice_model, cfg.voice_ref_audio, cfg.voice_ref_text, cfg.voice_chunk_size).render(text)
    except Exception as e:
        logger.warning(f"Couldn't make the voicemail greeting in your voice: {e}")
        return None


def _elevenlabs_knobs(cfg: Config) -> dict:
    knobs = {"stability": cfg.elevenlabs_stability, "similarity_boost": cfg.elevenlabs_similarity,
             "style": cfg.elevenlabs_style, "speed": cfg.elevenlabs_speed}
    return {k: v for k, v in knobs.items() if v is not None}


def _elevenlabs_render(cfg: Config, text: str):
    """One-off clip through the ElevenLabs REST API (used for the voicemail greeting)."""
    import httpx
    import numpy as np

    rate = 24000
    try:
        r = httpx.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{cfg.elevenlabs_voice_id}",
            params={"output_format": f"pcm_{rate}"},
            headers={"xi-api-key": cfg.elevenlabs_api_key},
            json={"text": text, "model_id": cfg.elevenlabs_model,
                  **({"voice_settings": k} if (k := _elevenlabs_knobs(cfg)) else {})},
            timeout=30,
        )
        r.raise_for_status()
        return np.frombuffer(r.content, dtype="<i2").astype(np.float32) / 32768.0, rate
    except Exception as e:
        logger.warning(f"Couldn't make the voicemail greeting with ElevenLabs: {e}")
        return None
