# call-twin

AI that answers Wyatt's missed calls in his cloned voice. Setup steps: **[SETUP.md](SETUP.md)**.

How a call flows: your carrier forwards an unanswered call to a Twilio number. Twilio streams the audio to this PC through a free Cloudflare tunnel. On the PC, faster-whisper does the listening, Claude Haiku decides what to say, and Qwen3-TTS speaks it in your cloned voice. The call is recorded on the PC. When it ends, the PC makes a summary, saves the encrypted transcript, summary and recording to text-bridge (Supabase), and pushes the summary to your phone.

| Milestone | Status |
| --- | --- |
| 1. Voice test (`voice-test/`) | built, waiting on your run |
| 2. Talk to it locally (`talk.bat`) | built |
| 3. Phone number (`answer-calls.bat`, Twilio + tunnel) | built, needs a Twilio number |
| 4. Forwarding + voicemail for strangers / PC busy | built (PC-off voicemail is a Twilio setting) |
| 5. text-bridge hookup (caller lookup, allow-list, notification) | built; needs the text-bridge `calls` deploy |
| 6. Call log (encrypted transcript, summary, recording; Claude tools) | built |
| 7. Live listen-in + take over | not started |

## Layout

- `calltwin/bot.py`: one call (Pipecat pipeline: Whisper -> Haiku -> your voice, plus the recorder)
- `calltwin/voices.py`: voice engine switch (`CT_VOICE=qwen|pocket`); add CosyVoice here if it wins the test
- `calltwin/qwen_tts.py`: the cloned voice as a streaming Pipecat TTS service
- `calltwin/persona.py`: what the brain is told (persona.md, your texting style, recent texts with the caller, rules)
- `calltwin/server.py`: Twilio webhooks and the audio websocket, with signature checks and one-time sessions
- `calltwin/aftercall.py`: summary, local copy, save to text-bridge, push notification
- `calltwin/talk.py`: local mic mode
- `tests/`: run `python -m pytest` (no GPU or keys needed)
