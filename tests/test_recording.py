import io

import numpy as np
import pytest

from calltwin.recording import encode, to_wav


def tone(seconds=2, rate=8000):
    t = np.arange(rate * seconds) / rate
    return (np.sin(2 * np.pi * 300 * t) * 6000).astype("<i2").tobytes()


def test_opus_is_small_and_playable():
    av = pytest.importorskip("av")
    data, mime, ext = encode(tone(10), 8000, 1)
    assert (mime, ext) == ("audio/ogg", "ogg") and data[:4] == b"OggS"
    assert len(data) < len(to_wav(tone(10), 8000, 1)) / 5
    c = av.open(io.BytesIO(data))
    assert abs(c.duration / 1e6 - 10) < 0.2
