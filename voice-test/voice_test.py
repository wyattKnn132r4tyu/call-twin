"""
Call twin, milestone 1: voice-clone test.

Takes a recording of you talking, cuts a few clean 8-15 second clips out of it,
clones your voice from each clip with Qwen3-TTS (0.6B and 1.7B), and measures
how fast it starts talking. Writes everything to results/ and opens a page
where you can listen to it all.

Run it with 2-run-test.bat, not directly.
"""

import gc
import html
import json
import os
import platform
import sys
import time
import traceback
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
AUDIO_EXTS = {".m4a", ".wav", ".mp3", ".aac", ".ogg", ".opus", ".flac", ".webm", ".mp4", ".wma"}

MODELS = [
    "Qwen/Qwen3-TTS-12Hz-0.6B-Base",
    "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
]

# Short, phone-call style lines. These are what the fake you would actually say.
TEST_LINES = [
    "Hey, what's up?",
    "Oh nice, yeah I'm down for that.",
    "Wait, what time did you say?",
    "Ah man, I can't really talk right now. Can I call you back later tonight?",
    "Yeah no, that's fine, just text me the address and I'll be there.",
    "Haha, okay okay. Alright, talk to you later.",
]

CLIP_MIN_S = 8.0
CLIP_MAX_S = 15.0
NUM_CLIPS = 3
CHUNK_SIZE = 4  # codec steps per streamed chunk (~1/3 s of audio). Smaller = faster first audio.


def log(msg=""):
    print(msg, flush=True)


# ---------------------------------------------------------------- setup helpers

def add_torch_dlls():
    """faster-whisper's GPU mode on Windows needs cuBLAS/cuDNN DLLs. PyTorch ships them; point Windows at them."""
    import torch
    lib = Path(torch.__file__).parent / "lib"
    if hasattr(os, "add_dll_directory") and lib.exists():
        os.add_dll_directory(str(lib))
        os.environ["PATH"] = str(lib) + os.pathsep + os.environ.get("PATH", "")


def system_report():
    import psutil
    import torch
    rep = {
        "os": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
        "torch": torch.__version__,
        "cuda_available": torch.cuda.is_available(),
        "ram_gb": round(psutil.virtual_memory().total / 1e9, 1),
        "free_disk_gb": round(psutil.disk_usage(str(HERE)).free / 1e9, 1),
    }
    if torch.cuda.is_available():
        p = torch.cuda.get_device_properties(0)
        rep["gpu"] = p.name
        rep["vram_gb"] = round(p.total_memory / 1e9, 1)
    return rep


def find_recording():
    cands = [p for p in HERE.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTS]
    if not cands:
        sr = Path.home() / "Documents" / "Sound recordings"
        if sr.exists():
            cands = [p for p in sr.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTS]
            if cands:
                log(f"No recording in the voice-test folder, so using your newest Sound Recorder file.")
    if not cands:
        return None
    return max(cands, key=lambda p: p.stat().st_mtime)


# ---------------------------------------------------------------- step 1: clips

def transcribe(rec_path):
    from faster_whisper import WhisperModel
    from faster_whisper.audio import decode_audio

    audio16 = decode_audio(str(rec_path), sampling_rate=16000)
    log(f"Recording is {len(audio16) / 16000 / 60:.1f} minutes long.")
    if len(audio16) < 16000 * 30:
        log("WARNING: that's under 30 seconds. It'll still run, but record 5-10 minutes for a fair test.")

    model = None
    for device, ctype in (("cuda", "float16"), ("cpu", "int8")):
        try:
            log(f"Loading speech-to-text (large-v3-turbo) on {device}...")
            model = WhisperModel("large-v3-turbo", device=device, compute_type=ctype)
            t0 = time.time()
            segs, _info = model.transcribe(audio16, language="en", vad_filter=True,
                                           condition_on_previous_text=False)
            segs = list(segs)
            stt = {"device": device, "seconds": round(time.time() - t0, 1),
                   "audio_minutes": round(len(audio16) / 16000 / 60, 2)}
            log(f"Transcribed in {stt['seconds']}s on {device}.")
            del model
            gc.collect()
            return segs, stt
        except Exception as e:  # GPU DLL trouble etc. -> fall back to CPU
            log(f"  {device} didn't work ({type(e).__name__}: {str(e)[:150]}). Trying the next option.")
            model = None
            gc.collect()
    raise RuntimeError("Speech-to-text failed on both GPU and CPU.")


def pick_clips(segs):
    """Group back-to-back sentences into 8-15 s windows, score them, keep the best few spread across the recording."""
    windows = []
    for i in range(len(segs)):
        start = segs[i].start
        text, scores, end = [], [], None
        for j in range(i, len(segs)):
            s = segs[j]
            if j > i and s.start - segs[j - 1].end > 0.7:  # a long pause breaks the window
                break
            if s.end - start > CLIP_MAX_S:
                break
            text.append(s.text.strip())
            scores.append(s.avg_logprob - 2 * s.no_speech_prob - max(0, s.compression_ratio - 2.4))
            end = s.end
            if end - start >= CLIP_MIN_S:
                dur = end - start
                windows.append({
                    "start": max(0.0, start - 0.1), "end": end + 0.15, "dur": dur,
                    "text": " ".join(text),
                    "score": sum(scores) / len(scores) + 0.02 * dur,
                })
    windows.sort(key=lambda w: w["score"], reverse=True)
    chosen = []
    for w in windows:
        if all(w["end"] + 5 < c["start"] or w["start"] > c["end"] + 5 for c in chosen):
            chosen.append(w)
        if len(chosen) == NUM_CLIPS:
            break
    chosen.sort(key=lambda w: w["start"])
    return chosen


def parse_time(t):
    """'4:10' or '250' or '1:02:03' -> seconds."""
    secs = 0.0
    for part in t.strip().split(":"):
        secs = secs * 60 + float(part)
    return secs


def clips_from_times(spec, segs):
    """--clips "4:10-4:24,9:02-9:15": use exactly these stretches; text comes from the transcript."""
    out = []
    for item in spec.split(","):
        a, b = item.split("-")
        start, end = parse_time(a), parse_time(b)
        inside = [s for s in segs if s.end > start and s.start < end]
        if not inside:
            log(f"  Nothing was said between {a} and {b}; skipping that one.")
            continue
        # Snap to whole sentences so the clip's words match its text exactly.
        start, end = min(s.start for s in inside), max(s.end for s in inside)
        out.append({"start": max(0.0, start - 0.1), "end": end + 0.15, "dur": end - start,
                    "text": " ".join(s.text.strip() for s in inside), "score": 0.0})
    return out


def write_transcript(segs):
    lines = [f"{int(s.start // 60)}:{s.start % 60:04.1f}  {s.text.strip()}" for s in segs]
    (RESULTS / "transcript.txt").write_text("\n".join(lines), encoding="utf-8")


def save_clips(rec_path, clips):
    import soundfile as sf
    from faster_whisper.audio import decode_audio

    audio24 = decode_audio(str(rec_path), sampling_rate=24000)
    out = []
    for n, c in enumerate(clips, 1):
        piece = audio24[int(c["start"] * 24000): int(c["end"] * 24000)]
        peak = float(abs(piece).max()) or 1.0
        piece = piece * min(1.0, 0.9 / peak)
        path = RESULTS / f"clip{n}_original.wav"
        sf.write(path, piece, 24000)
        out.append({**c, "n": n, "path": path})
        log(f"  Clip {n}: {c['dur']:.1f}s  \"{c['text'][:80]}...\"")
    return out


# ---------------------------------------------------------------- step 2: clone

def phone_version(wav, sr):
    """Roughly what a caller hears: 8 kHz, 300-3400 Hz band."""
    import numpy as np
    from scipy.signal import butter, resample_poly, sosfilt
    from math import gcd
    g = gcd(int(sr), 8000)
    y = resample_poly(wav.astype("float32"), 8000 // g, int(sr) // g)
    sos = butter(4, [300, 3400], btype="bandpass", fs=8000, output="sos")
    y = sosfilt(sos, y)
    peak = float(np.abs(y).max()) or 1.0
    return (y * min(1.0, 0.9 / peak)).astype("float32")


def run_model(model_name, clips):
    import numpy as np
    import soundfile as sf
    import torch
    from faster_qwen3_tts import FasterQwen3TTS

    short = model_name.split("-")[-2]  # 0.6B / 1.7B
    log(f"\n=== {short} model ===")
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    t0 = time.time()
    model = FasterQwen3TTS.from_pretrained(model_name)
    log("Warming up (first run is always slow)...")
    model.warmup(prefill_len=100)
    load_s = time.time() - t0

    res = {"model": short, "load_seconds": round(load_s, 1), "clips": []}
    for c in clips:
        ref, ref_text = str(c["path"]), c["text"]
        # Warm up this voice so reference processing isn't counted as lag (the real system does it once at startup).
        for _ in model.generate_voice_clone_streaming(text="Okay.", language="English", ref_audio=ref,
                                                      ref_text=ref_text, chunk_size=CHUNK_SIZE):
            pass
        lines = []
        for k, line in enumerate(TEST_LINES, 1):
            chunks, sr, t_first = [], None, None
            t_start = time.perf_counter()
            for chunk, sr, _timing in model.generate_voice_clone_streaming(
                    text=line, language="English", ref_audio=ref, ref_text=ref_text, chunk_size=CHUNK_SIZE):
                if t_first is None:
                    t_first = time.perf_counter() - t_start
                chunks.append(np.asarray(chunk, dtype="float32").reshape(-1))
            total = time.perf_counter() - t_start
            wav = np.concatenate(chunks) if chunks else np.zeros(1, "float32")
            audio_s = len(wav) / sr
            base = RESULTS / f"{short}_clip{c['n']}_line{k}"
            sf.write(f"{base}.wav", wav, sr)
            sf.write(f"{base}_phone.wav", phone_version(wav, sr), 8000)
            lines.append({"line": line, "first_audio_ms": round((t_first or total) * 1000),
                          "speed_x_realtime": round(audio_s / total, 2), "audio_seconds": round(audio_s, 2),
                          "file": f"{base.name}_phone.wav", "file_full": f"{base.name}.wav"})
            log(f"  clip {c['n']} line {k}: first audio {lines[-1]['first_audio_ms']} ms, "
                f"{lines[-1]['speed_x_realtime']}x real time")
        res["clips"].append({"n": c["n"], "lines": lines})

    res["peak_vram_gb"] = round(torch.cuda.max_memory_allocated() / 1e9, 2)
    all_ttfa = sorted(l["first_audio_ms"] for c in res["clips"] for l in c["lines"])
    all_rtf = [l["speed_x_realtime"] for c in res["clips"] for l in c["lines"]]
    res["median_first_audio_ms"] = all_ttfa[len(all_ttfa) // 2]
    res["worst_first_audio_ms"] = all_ttfa[-1]
    res["min_speed_x_realtime"] = min(all_rtf)
    log(f"{short}: median first audio {res['median_first_audio_ms']} ms, worst {res['worst_first_audio_ms']} ms, "
        f"slowest {res['min_speed_x_realtime']}x real time, peak GPU memory {res['peak_vram_gb']} GB")
    del model
    gc.collect()
    torch.cuda.empty_cache()
    return res


# ---------------------------------------------------------------- step 3: report

def verdict(r):
    if r["min_speed_x_realtime"] < 1.0:
        return "Too slow: it can't keep up with real time on this PC."
    m = r["median_first_audio_ms"]
    if m <= 450:
        return "Fast enough for calls."
    if m <= 750:
        return "Usable, but you'd notice the pause. Fillers like 'yeah' would hide it."
    return "Too laggy for live calls as-is."


def write_page(sysrep, stt, clips, model_results, errors):
    def player(f):
        return f'<audio controls preload="none" src="{html.escape(f)}"></audio>'

    parts = [
        "<!doctype html><meta charset=utf-8><title>Voice test results</title>",
        "<style>body{font:16px system-ui;max-width:1000px;margin:2em auto;padding:0 1em}"
        "table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #ddd;padding:6px;text-align:left;vertical-align:middle}"
        "audio{height:32px;width:240px}.v{font-weight:600}.err{color:#b00}</style>",
        "<h1>Voice clone test</h1>",
        "<p>Everything below plays the <b>phone-quality</b> version, which is what a caller would hear. "
        "Listen to your original clip first, then the clones made from it. Score each: does it sound like you?</p>",
        "<h2>Your PC</h2><pre>" + html.escape(json.dumps(sysrep, indent=2)) + "</pre>",
    ]
    if stt:
        parts.append(f"<p>Speech-to-text ran on <b>{stt['device']}</b>: {stt['audio_minutes']} min of audio in {stt['seconds']} s.</p>")
    for e in errors:
        parts.append(f"<p class=err>{html.escape(e)}</p>")
    for r in model_results:
        parts.append(f"<h2>{r['model']} model</h2><p class=v>{html.escape(verdict(r))}</p>"
                     f"<p>Median time to first sound: <b>{r['median_first_audio_ms']} ms</b> "
                     f"(worst {r['worst_first_audio_ms']} ms). Slowest speed: {r['min_speed_x_realtime']}x real time. "
                     f"Peak GPU memory: {r['peak_vram_gb']} GB.</p>")
        for c in r["clips"]:
            clip = next(x for x in clips if x["n"] == c["n"])
            parts.append(f"<h3>Cloned from clip {c['n']}</h3><p>Original: {player(clip['path'].name)}"
                         f"<br><small>{html.escape(clip['text'])}</small></p><table>"
                         "<tr><th>Line</th><th>Clone (phone quality)</th><th>First sound</th></tr>")
            for l in c["lines"]:
                parts.append(f"<tr><td>{html.escape(l['line'])}</td><td>{player(l['file'])}</td>"
                             f"<td>{l['first_audio_ms']} ms</td></tr>")
            parts.append("</table>")
    parts.append("<p>Full-quality versions are in the results folder too (files without _phone).</p>")
    page = RESULTS / "results.html"
    page.write_text("\n".join(parts), encoding="utf-8")
    return page


class Tee:
    """Copy everything printed into results/log.txt, so it can be read back later."""
    def __init__(self, stream, f):
        self.stream, self.f = stream, f

    def write(self, s):
        self.stream.write(s)
        self.f.write(s)
        self.f.flush()

    def flush(self):
        self.stream.flush()


CLIPS_ARG = None


def main():
    global CLIPS_ARG
    # Optional: python voice_test.py --clips "4:10-4:24,9:02-9:15,12:30-12:44"
    # (minutes:seconds in the recording). Full transcript with times: results/transcript.txt
    if "--clips" in sys.argv:
        CLIPS_ARG = sys.argv[sys.argv.index("--clips") + 1]
    RESULTS.mkdir(exist_ok=True)
    logf = open(RESULTS / "log.txt", "w", encoding="utf-8")
    sys.stdout, sys.stderr = Tee(sys.stdout, logf), Tee(sys.stderr, logf)
    errors, stt, clips, model_results = [], None, [], []
    add_torch_dlls()
    sysrep = system_report()
    log("Your PC: " + json.dumps(sysrep))
    if not sysrep["cuda_available"]:
        log("\nYour graphics card isn't usable by PyTorch. Update your NVIDIA driver (NVIDIA App or nvidia.com/drivers), "
            "restart, and run this again.")
        return 1

    rec = find_recording()
    if rec is None:
        log("\nNo recording found. Put your recording (any .m4a/.mp3/.wav) in this folder: " + str(HERE))
        return 1
    log(f"Using recording: {rec.name}")

    log("\nStep 1 of 3: finding good clips of your voice")
    segs, stt = transcribe(rec)
    write_transcript(segs)
    if CLIPS_ARG:
        log(f"Using the clips you chose: {CLIPS_ARG}")
        picked = clips_from_times(CLIPS_ARG, segs)
    else:
        picked = pick_clips(segs)
    if not picked:
        log("Couldn't find any 8-15 second stretch of steady talking. Record again, talking without long pauses.")
        return 1
    clips = save_clips(rec, picked)

    log("\nStep 2 of 3: cloning your voice (models download the first time, ~7 GB, be patient)")
    for m in MODELS:
        try:
            model_results.append(run_model(m, clips))
        except Exception as e:
            msg = f"{m} failed: {type(e).__name__}: {e}"
            log(msg)
            traceback.print_exc()
            errors.append(msg)

    log("\nStep 3 of 3: writing results")
    summary = {"pc": sysrep, "stt": stt, "clips": [{k: v for k, v in c.items() if k != "path"} for c in clips],
               "models": model_results, "errors": errors}
    (RESULTS / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    page = write_page(sysrep, stt, clips, model_results, errors)
    log(f"\nDone. Opening {page}")
    webbrowser.open(page.as_uri())
    return 0 if model_results else 1


if __name__ == "__main__":
    sys.exit(main())
