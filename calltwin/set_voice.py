"""Use clip N from the voice test as the voice for calls.  set-voice.bat 2"""

from __future__ import annotations

import json
import shutil
import sys

from .config import ROOT


def main(argv: list[str]) -> int:
    results = ROOT / "voice-test" / "results"
    summary = results / "summary.json"
    if not summary.exists():
        print("Run the voice test first (voice-test\\2-run-test.bat).")
        return 1
    clips = json.loads(summary.read_text(encoding="utf-8")).get("clips", [])
    try:
        n = int(argv[0])
        clip = next(c for c in clips if c["n"] == n)
    except (IndexError, ValueError, StopIteration):
        print(f"Which clip sounded most like you? Usage: set-voice.bat 1   (you have clips {[c['n'] for c in clips]})")
        return 1
    (ROOT / "voice").mkdir(exist_ok=True)
    shutil.copyfile(results / f"clip{n}_original.wav", ROOT / "voice" / "ref.wav")
    (ROOT / "voice" / "ref.txt").write_text(clip["text"].strip(), encoding="utf-8")
    print(f"Done. Calls will use clip {n}: \"{clip['text'][:80]}...\"")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
