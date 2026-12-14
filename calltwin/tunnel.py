"""Free public https URL for this PC via a Cloudflare quick tunnel (no account, no open ports).

The URL changes every time it starts, so the server re-points your Twilio number at it.
"""

from __future__ import annotations

import asyncio
import re
import shutil

from loguru import logger

from .config import ROOT

URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


def cloudflared_path() -> str | None:
    local = ROOT / "tools" / "cloudflared.exe"
    if local.exists():
        return str(local)
    return shutil.which("cloudflared")


async def start_quick_tunnel(port: int, timeout: float = 45) -> tuple[str, asyncio.subprocess.Process]:
    exe = cloudflared_path()
    if not exe:
        raise RuntimeError("cloudflared not found. Run setup.bat again, or set CT_PUBLIC_URL.")
    proc = await asyncio.create_subprocess_exec(
        exe, "tunnel", "--no-autoupdate", "--url", f"http://localhost:{port}",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )

    async def find_url() -> str:
        assert proc.stdout
        while True:
            line = await proc.stdout.readline()
            if not line:
                raise RuntimeError("cloudflared exited before giving a URL")
            m = URL_RE.search(line.decode(errors="replace"))
            if m:
                return m.group(0)

    url = await asyncio.wait_for(find_url(), timeout)

    async def drain():  # keep reading so the pipe never fills up and blocks cloudflared
        assert proc.stdout
        while await proc.stdout.readline():
            pass

    # Keep a reference (asyncio holds tasks weakly). If this got garbage-collected the pipe
    # would fill up, cloudflared would block, and calls would stop reaching the PC.
    proc._drain_task = asyncio.create_task(drain())  # type: ignore[attr-defined]
    logger.info(f"Tunnel up: {url}")
    return url, proc
