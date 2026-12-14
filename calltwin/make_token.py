"""Make the secret this PC uses to talk to text-bridge.

Writes the token into .env, and prints the fingerprint (sha256) you paste into
Supabase as TB_PC_TOKEN_SHA256. The token itself never leaves this PC.
"""

from __future__ import annotations

import hashlib
import re
import secrets

from .config import ROOT


def main() -> None:
    env = ROOT / ".env"
    text = env.read_text(encoding="utf-8") if env.exists() else ""
    m = re.search(r"^TEXT_BRIDGE_PC_TOKEN=(\S+)", text, re.M)
    if m:
        token = m.group(1)
        print("You already have a token in .env; showing its fingerprint again.")
    else:
        token = secrets.token_urlsafe(32)
        if re.search(r"^TEXT_BRIDGE_PC_TOKEN=\s*$", text, re.M):
            text = re.sub(r"^TEXT_BRIDGE_PC_TOKEN=\s*$", f"TEXT_BRIDGE_PC_TOKEN={token}", text, flags=re.M)
        else:
            text += f"\nTEXT_BRIDGE_PC_TOKEN={token}\n"
        env.write_text(text, encoding="utf-8")
        print("Saved a new token in .env.")
    print()
    print("In Supabase (text bridge project) > Edge Functions > Secrets, add:")
    print("  Name:  TB_PC_TOKEN_SHA256")
    print("  Value: " + hashlib.sha256(token.encode()).hexdigest())


if __name__ == "__main__":
    main()
