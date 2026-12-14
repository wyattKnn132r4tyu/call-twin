import asyncio
import datetime as dt

from calltwin.aftercall import CallResult, notification_text, summarize, transcript_from_context
from calltwin.config import Config
from calltwin.persona import Caller, build_system_prompt

MOM = {
    "known": True, "phone": "+15551234567", "name": "Mom",
    "recent": [{"from": "them", "text": "bring the chairs", "sent_at": "x"}, {"from": "me", "text": "ya ok", "sent_at": "y"}],
    "style": {"profile": {"texts_analyzed": 40, "typical_length_words": 5, "favorite_words": ["lol", "bet"],
                          "slang_and_abbreviations": [{"word": "idk", "times": 4}]}},
}
NOW = dt.datetime(2026, 12, 11, 18, 5)


def test_known_caller_prompt_has_context_and_rules():
    p = build_system_prompt(Config(), Caller.from_lookup("+15551234567", MOM), now=NOW)
    assert "The caller is Mom" in p
    assert "Them: bring the chairs" in p and "You: ya ok" in p
    assert "idk" in p and "about 5 words" in p
    assert "tell the truth" in p and "911" in p and "end_call" in p
    assert "Friday December 11, 6:05 PM" in p


def test_unknown_caller_prompt_is_careful():
    p = build_system_prompt(Config(), Caller.from_lookup("+15550001111", None), now=NOW)
    assert "isn't in your contacts" in p and "+15550001111" in p
    assert "Them:" not in p


def test_greeting():
    assert Caller.from_lookup("+1", MOM).greeting() == "Hey Mom, what's up?"
    assert Caller.from_lookup("+1", {**MOM, "name": "Dr. Smith-Jones"}).greeting() == "Hello?"
    assert Caller.from_lookup("+1", None).greeting() == "Hello?"


def test_transcript_from_context_keeps_only_spoken_turns():
    msgs = [
        {"role": "system", "content": "secret rules"},
        {"role": "assistant", "content": "Hey Mom, what's up?"},
        {"role": "user", "content": [{"type": "text", "text": "did you get   my text"}]},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "1", "name": "end_call", "input": {}}]},
        {"role": "tool", "content": "{}"},
        {"role": "assistant", "content": "yeah, bye"},
    ]
    assert transcript_from_context(msgs) == [
        {"who": "me", "text": "Hey Mom, what's up?"},
        {"who": "caller", "text": "did you get my text"},
        {"who": "me", "text": "yeah, bye"},
    ]


def test_empty_call_summary_needs_no_api():
    s = asyncio.run(summarize(Config(), Caller(), [], "ai"))
    assert s["summary"].startswith("They hung up") and s["urgent"] is False


def test_notification_text():
    r = CallResult(call_sid="CA1", caller=Caller.from_lookup("+1", MOM), started_at=NOW, duration_s=130)
    s = {"summary": "Mom wants chairs.", "todo": ["Bring chairs Sunday"], "urgent": False}
    title, body = notification_text(Config(), r, s)
    assert title == "Call from Mom (2 min)"
    assert "- Bring chairs Sunday" in body
    title, body = notification_text(Config(notify_detail="short"), r, {**s, "urgent": True})
    assert title.startswith("URGENT") and "chairs" not in body


def test_guessable_ntfy_topic_is_refused():
    from calltwin.config import Config

    assert any("NTFY_TOPIC" in p for p in Config(ntfy_topic="wyattcalls").problems(phone=False))
    assert not any("NTFY_TOPIC" in p for p in Config(ntfy_topic="wyatt-calls-7f3k9q2m").problems(phone=False))
