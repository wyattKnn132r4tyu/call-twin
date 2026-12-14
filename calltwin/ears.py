"""Speech-to-text: faster-whisper on your GPU, loaded once and shared by every call."""

from __future__ import annotations

import os
import threading
from pathlib import Path

from loguru import logger

from .config import Config


def add_cuda_dlls() -> None:
    """On Windows, faster-whisper's GPU mode needs cuBLAS/cuDNN DLLs. PyTorch ships them."""
    try:
        import torch
    except ImportError:
        return
    lib = Path(torch.__file__).parent / "lib"
    if hasattr(os, "add_dll_directory") and lib.exists():
        os.add_dll_directory(str(lib))
        os.environ["PATH"] = str(lib) + os.pathsep + os.environ.get("PATH", "")


_models: dict = {}
_lock = threading.Lock()


def whisper_model(name: str, device: str = "auto"):
    from faster_whisper import WhisperModel

    with _lock:
        key = (name, device)
        if key not in _models:
            logger.info(f"Loading speech-to-text {name}...")
            compute = "default"
            try:
                _models[key] = WhisperModel(name, device=device, compute_type=compute)
            except Exception as e:  # usually missing CUDA DLLs; CPU still works, just slower
                logger.warning(f"GPU speech-to-text failed ({e}); using CPU")
                _models[key] = WhisperModel(name, device="cpu", compute_type="int8")
        return _models[key]


def make_stt(cfg: Config):
    from pipecat.services.whisper.stt import WhisperSTTService

    class SharedWhisperSTT(WhisperSTTService):
        def _load(self):
            self._model = whisper_model(cfg.stt_model, cfg.stt_device)

    return SharedWhisperSTT(settings=WhisperSTTService.Settings(model=cfg.stt_model))


def transcribe_file(cfg: Config, path: Path) -> str:
    """Whole-file transcription, for voicemails."""
    segs, _ = whisper_model(cfg.stt_model, cfg.stt_device).transcribe(str(path), language="en", vad_filter=True)
    return " ".join(s.text.strip() for s in segs).strip()
