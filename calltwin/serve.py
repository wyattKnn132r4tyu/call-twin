"""Answer real phone calls. Started by answer-calls.bat."""

from __future__ import annotations

import asyncio
import sys

from loguru import logger

from .config import DATA, Config
from .ears import add_cuda_dlls, whisper_model
from .server import CallServer, make_greeting
from .twilio_api import Twilio
from .tunnel import start_quick_tunnel
from .voices import preload


async def main() -> int:
    DATA.mkdir(exist_ok=True)
    logger.add(DATA / "calltwin.log", rotation="5 MB", retention=5, level="INFO")
    cfg = Config.from_env()
    problems = cfg.problems(phone=True)
    if problems:
        for p in problems:
            logger.error(p)
        return 1

    add_cuda_dlls()
    preload(cfg)  # voice model on the GPU
    whisper_model(cfg.stt_model, cfg.stt_device)  # ears
    make_greeting(cfg)

    server = CallServer(cfg)
    tunnel = None
    if not cfg.public_url:
        server.public_url, tunnel = await start_quick_tunnel(cfg.port)
        await Twilio(cfg.twilio_account_sid, cfg.twilio_auth_token).point_number_at(
            cfg.twilio_number, f"{server.public_url}/twilio/voice"
        )
        logger.info(f"Pointed {cfg.twilio_number} at this PC")

    import uvicorn

    config = uvicorn.Config(server.app, host="127.0.0.1", port=cfg.port, log_level="warning")
    logger.info(f"Ready. Calls to {cfg.twilio_number or 'your Twilio number'} will be answered here. Close this window to stop.")
    try:
        await uvicorn.Server(config).serve()
    finally:
        if tunnel:
            tunnel.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
