"""Turn the call's raw audio into a small file: Opus in Ogg (~1 MB per 10 min), WAV if that fails."""

from __future__ import annotations

import io
import wave

from loguru import logger


def to_wav(pcm16: bytes, sample_rate: int, channels: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(pcm16)
    return buf.getvalue()


def to_opus(pcm16: bytes, sample_rate: int, channels: int, bitrate: int = 16000) -> bytes:
    import av
    import numpy as np

    samples = np.frombuffer(pcm16, dtype="<i2").reshape(-1, channels).T.copy()  # (channels, n)
    out = io.BytesIO()
    with av.open(out, mode="w", format="ogg") as container:
        stream = container.add_stream("libopus", rate=48000)
        stream.bit_rate = bitrate
        stream.layout = "mono" if channels == 1 else "stereo"
        resampler = av.AudioResampler(format="s16", layout=stream.layout.name, rate=48000)
        frame = av.AudioFrame.from_ndarray(samples, format="s16p" if channels > 1 else "s16", layout=stream.layout.name)
        frame.sample_rate = sample_rate
        for f in resampler.resample(frame):
            for packet in stream.encode(f):
                container.mux(packet)
        for f in resampler.resample(None):
            for packet in stream.encode(f):
                container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)
    return out.getvalue()


def encode(pcm16: bytes, sample_rate: int, channels: int) -> tuple[bytes, str, str]:
    """(file bytes, mime type, extension)."""
    try:
        return to_opus(pcm16, sample_rate, channels), "audio/ogg", "ogg"
    except Exception as e:
        logger.warning(f"Opus encoding failed ({e}); saving WAV instead")
        return to_wav(pcm16, sample_rate, channels), "audio/wav", "wav"
