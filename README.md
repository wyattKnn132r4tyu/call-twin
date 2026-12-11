# call-twin

AI that answers Wyatt's missed calls in his cloned voice. Plan: see the plan doc in the project.

Milestones:
1. `voice-test/`: voice-clone quality and lag test on the home PC. **(current)**
2. Talk to it locally (mic, ears -> brain -> voice loop).
3. Put it on a phone number (Twilio + Cloudflare Tunnel).
4. Carrier forwarding + voicemail fallback.
5. Hook into text-bridge (caller ID, context, summary text, allow-list).
6. Call log (transcript, summary, recording in Supabase).
7. Live listen-in + take over.
