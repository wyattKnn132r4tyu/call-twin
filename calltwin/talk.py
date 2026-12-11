"""Talk to your AI twin through your PC's mic and speakers. No phone number needed.

    talk.bat                 pretend an unknown number is calling
    talk.bat +15551234567    pretend that contact is calling (loads your texts with them from text-bridge)

Use headphones, or it hears itself through the speakers.
"""

from __future__ import annotations

import asyncio
import sys

from loguru import logger

from .aftercall import finish
from .config import DATA, Config
from .ears import add_cuda_dlls
from .persona import Caller
from .textbridge import TextBridge


async def main(argv: list[str]) -> int:
    cfg = Config.from_env()
    problems = [p for p in cfg.problems(phone=False) if "CT_ANSWER" not in p]
    if problems:
        for p in problems:
            logger.error(p)
        return 1
    add_cuda_dlls()
    from pipecat.transports.local.audio import LocalAudioTransport, LocalAudioTransportParams

    from .bot import run_call

    number = argv[0] if argv else None
    bridge = TextBridge(cfg)
    caller = Caller.from_lookup(number, await bridge.lookup(number))
    logger.info(f"Pretending {caller.label} is calling. Talk now; press Ctrl+C to hang up.")

    transport = LocalAudioTransport(LocalAudioTransportParams(audio_in_enabled=True, audio_out_enabled=True))
    result = await run_call(
        cfg, transport, caller, f"local-{int(asyncio.get_running_loop().time())}",
        sample_rate_in=16000, sample_rate_out=24000, handle_sigint=True, greet_when_connected=False,
    )
    # Local tests are saved on this PC only, never to text-bridge, and no push.
    cfg.ntfy_topic = ""
    out = await finish(cfg, result, TextBridge(Config()))
    logger.info(f"Summary: {out['summary']['summary']}  (saved under {DATA / 'calls'})")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
