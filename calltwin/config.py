"""Settings, read from the .env file next to the repo root.

Everything has a sensible default except the keys that cost money or identify
you (Anthropic key, Twilio, text-bridge token), which stay empty until you fill
them in. Missing optional pieces just switch that feature off.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"  # local copies of calls, greeting audio, logs


def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:  # tests don't need it
        return
    load_dotenv(ROOT / ".env", override=False)


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _float(value: str) -> float | None:
    return float(value) if value.strip() else None


def _path(value: str) -> Path:
    p = Path(value)
    return p if p.is_absolute() else ROOT / p


@dataclass
class Config:
    owner_name: str = "Wyatt"
    anthropic_api_key: str = ""
    llm_model: str = "claude-haiku-5-5"

    # Voice. "qwen" = cloned voice on the GPU (faster-qwen3-tts); "pocket" = CPU fallback.
    voice_engine: str = "qwen"
    voice_model: str = "Qwen/Qwen3-TTS-12Hz-1.7B-Base"
    voice_ref_audio: Path = field(default_factory=lambda: ROOT / "voice" / "ref.wav")
    voice_ref_text: str = ""
    voice_chunk_size: int = 4
    # ElevenLabs (CT_VOICE=elevenlabs): your cloned voice in the cloud, no GPU needed.
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = ""
    elevenlabs_model: str = "eleven_flash_v2_5"
    # Delivery knobs (blank = ElevenLabs' saved settings for the voice).
    elevenlabs_stability: float | None = None
    elevenlabs_similarity: float | None = None
    elevenlabs_style: float | None = None
    elevenlabs_speed: float | None = None

    # Ears.
    stt_model: str = "deepdml/faster-whisper-large-v3-turbo-ct2"
    stt_device: str = "auto"

    # Who gets the AI. "contacts" = only people synced in text-bridge; "everyone".
    answer: str = "contacts"
    max_call_minutes: int = 15

    # text-bridge (Supabase). Empty URL = no caller lookup and nothing saved to the cloud.
    text_bridge_url: str = ""
    text_bridge_token: str = ""

    # After-call notification (ntfy.sh push). Empty topic = no notification.
    ntfy_server: str = "https://ntfy.sh"
    ntfy_topic: str = ""
    notify_detail: str = "full"  # "full" puts the summary in the push; "short" says only who called

    # Phone side.
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_number: str = ""  # your Twilio number in +1... form, so we can point it at the tunnel
    public_url: str = ""  # set if you have a fixed https URL; otherwise a Cloudflare quick tunnel is used
    port: int = 8765

    keep_local_copies: bool = True

    @classmethod
    def from_env(cls) -> "Config":
        _load_dotenv()
        ref_text = _env("CT_VOICE_REF_TEXT")
        ref_audio = _path(_env("CT_VOICE_REF", "voice/ref.wav"))
        ref_txt_file = ref_audio.with_suffix(".txt")
        if not ref_text and ref_txt_file.exists():
            ref_text = ref_txt_file.read_text(encoding="utf-8").strip()
        return cls(
            owner_name=_env("CT_OWNER_NAME", "Wyatt"),
            anthropic_api_key=_env("ANTHROPIC_API_KEY"),
            llm_model=_env("CT_LLM_MODEL", "claude-haiku-5-5"),
            voice_engine=_env("CT_VOICE", "qwen").lower(),
            voice_model=_env("CT_VOICE_MODEL", "Qwen/Qwen3-TTS-12Hz-1.7B-Base"),
            voice_ref_audio=ref_audio,
            voice_ref_text=ref_text,
            voice_chunk_size=int(_env("CT_VOICE_CHUNK", "4")),
            elevenlabs_api_key=_env("ELEVENLABS_API_KEY"),
            elevenlabs_voice_id=_env("ELEVENLABS_VOICE_ID"),
            elevenlabs_model=_env("CT_ELEVENLABS_MODEL", "eleven_flash_v2_5"),
            elevenlabs_stability=_float(_env("CT_ELEVENLABS_STABILITY")),
            elevenlabs_similarity=_float(_env("CT_ELEVENLABS_SIMILARITY")),
            elevenlabs_style=_float(_env("CT_ELEVENLABS_STYLE")),
            elevenlabs_speed=_float(_env("CT_ELEVENLABS_SPEED")),
            stt_model=_env("CT_STT_MODEL", "deepdml/faster-whisper-large-v3-turbo-ct2"),
            stt_device=_env("CT_STT_DEVICE", "auto"),
            answer=_env("CT_ANSWER", "contacts").lower(),
            max_call_minutes=int(_env("CT_MAX_CALL_MINUTES", "15")),
            text_bridge_url=_env("TEXT_BRIDGE_URL").rstrip("/"),
            text_bridge_token=_env("TEXT_BRIDGE_PC_TOKEN"),
            ntfy_server=_env("NTFY_SERVER", "https://ntfy.sh").rstrip("/"),
            ntfy_topic=_env("NTFY_TOPIC"),
            notify_detail=_env("CT_NOTIFY_DETAIL", "full").lower(),
            twilio_account_sid=_env("TWILIO_ACCOUNT_SID"),
            twilio_auth_token=_env("TWILIO_AUTH_TOKEN"),
            twilio_number=_env("TWILIO_NUMBER"),
            public_url=_env("CT_PUBLIC_URL").rstrip("/"),
            port=int(_env("CT_PORT", "8765")),
            keep_local_copies=_env("CT_KEEP_LOCAL_COPIES", "yes").lower() in ("1", "yes", "true", "on"),
        )

    def problems(self, *, phone: bool) -> list[str]:
        """Plain-English list of what's missing for this mode."""
        out = []
        if not self.anthropic_api_key:
            out.append("ANTHROPIC_API_KEY is empty. The brain needs it.")
        if self.voice_engine == "qwen" and not self.voice_ref_audio.exists():
            out.append(f"No voice sample at {self.voice_ref_audio}. Copy your best clip from the voice test there.")
        if self.voice_engine == "qwen" and not self.voice_ref_text:
            out.append(f"No transcript of the voice sample. Put it in {self.voice_ref_audio.with_suffix('.txt')}.")
        if self.voice_engine == "elevenlabs":
            if not self.elevenlabs_api_key:
                out.append("ELEVENLABS_API_KEY is empty. ElevenLabs > Developers > API keys.")
            if not self.elevenlabs_voice_id:
                out.append("ELEVENLABS_VOICE_ID is empty. ElevenLabs > Voices > your clone > copy the voice ID.")
        if self.voice_engine not in ("qwen", "pocket", "elevenlabs"):
            out.append("CT_VOICE must be qwen, elevenlabs or pocket.")
        if self.answer not in ("contacts", "everyone"):
            out.append("CT_ANSWER must be 'contacts' or 'everyone'.")
        if self.answer == "contacts" and not self.text_bridge_url:
            out.append("CT_ANSWER=contacts needs TEXT_BRIDGE_URL, or nobody counts as a contact. Use CT_ANSWER=everyone to test.")
        if self.ntfy_topic and (len(self.ntfy_topic) < 16 or self.ntfy_topic.isalpha()):
            out.append(
                "NTFY_TOPIC is too easy to guess, and anyone who guesses it reads your call summaries. "
                "Use 16+ characters with some random letters and numbers, e.g. wyatt-calls-7f3k9q2m."
            )
        if phone:
            if not (self.twilio_account_sid and self.twilio_auth_token):
                out.append("TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN are empty.")
            if not self.public_url and not self.twilio_number:
                out.append("Set TWILIO_NUMBER so the quick tunnel can point your Twilio number at this PC.")
        return out
