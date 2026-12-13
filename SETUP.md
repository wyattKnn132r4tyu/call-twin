# Setting up call twin

Do these in order. Each step says what it costs. Stop after any step and it still works up to that point.

## 1. Voice test (free, tonight)

Run the voice test first: `voice-test\README.md`. Run it from inside this folder (`call-twin\voice-test`), so its results end up where step 2 looks for them.

When it's done, tell Claude which clip and which model (small or big) sounded most like you.

## 2. Install the call software (free, ~30 min)

1. Double-click **setup.bat**. Let it run until it says **Setup done**.
2. Put your voice in `.env` (open it in Notepad):
   - **ElevenLabs (what you're using):** in ElevenLabs go to **Developers > API keys**, make a key with Text to Speech access, and paste it after `ELEVENLABS_API_KEY=`. Then open **Voices**, click your clone, copy its **Voice ID**, and paste it after `ELEVENLABS_VOICE_ID=`. Leave `CT_VOICE=elevenlabs`. Every word the AI says uses credits, so a 2-minute call costs about 1,000 to 2,000 credits.
   - **Free local voice instead:** set `CT_VOICE=qwen`, then run `set-voice.bat 2` in this folder, using the number of the clip that sounded most like you. If the **small** model won, change `CT_VOICE_MODEL` to `Qwen/Qwen3-TTS-12Hz-0.6B-Base`.
3. If you switch back and forth, only `CT_VOICE` changes. Everything else stays the same.
4. Open **persona.md** in Notepad and fill in a few facts about yourself. The AI may say anything in this file out loud, so don't put secrets in it.

## 3. Get a Claude API key (costs money: about 1 cent per call)

The brain is Claude Haiku. It needs its own key, separate from your Claude subscription.

1. Go to **console.anthropic.com** and sign in.
2. Go to **Billing** and add $5. That covers hundreds of calls.
3. Go to **API keys**, then **Create key**. Copy it.
4. Paste it into `.env` after `ANTHROPIC_API_KEY=`.

## 4. Talk to it on your PC (free)

Put on **headphones**. Without them, it hears itself through your speakers and talks to itself.

Double-click **talk.bat** and start talking, the way someone calling you would. Press **Ctrl+C** to hang up. You'll see a summary, and a copy goes in `data\calls`.

Tune `persona.md` until it sounds like you, then run it again.

## 5. Connect it to text-bridge (free)

This lets the AI know who's calling and what you've been texting them about, and saves every call so you can ask Claude about it later.

1. Tell Claude "deploy the calls part of text-bridge". That's a one-time server update, and Claude needs your OK for it.
2. Double-click **make-token.bat**. It saves a secret in `.env` and shows a long fingerprint.
3. In Supabase, open the **text bridge** project (dzqcvomjtwpwhkcxvbyl), then **Edge Functions**, then **Secrets**. Add a secret named `TB_PC_TOKEN_SHA256` and paste the fingerprint as its value.
4. Try it: `talk.bat +15551234567`, using a number from your synced contacts. The AI should know who "you" are talking to.

## 6. After-call notifications (free)

You get a push notification on your phone after every call. A real text would need paid Twilio registration, so this uses the free **ntfy** app instead.

1. Install **ntfy** from the Play Store.
2. Tap **+** and make up a long, random topic name, like `wyatt-calls-7f3k9q2m`. Anyone who knows the name can read it, so don't use something guessable.
3. Put the same name in `.env` after `NTFY_TOPIC=`.

## 7. Phone number (costs money: about $1.15/month plus about 1.3 cents per minute)

1. Sign up at **twilio.com** and upgrade the account, which takes a $20 top-up. Trial accounts play a "trial account" message to every caller, which gives the game away.
2. Buy a **US local number** with Voice. The cheapest one is fine.
3. From the Twilio console home page, copy the **Account SID** and **Auth Token** into `.env`, along with the number (`TWILIO_NUMBER=+1...`).
4. Double-click **answer-calls.bat**. It opens a free tunnel, points your Twilio number at this PC, and waits. Leave the window open.
5. From another phone, call your **Twilio** number. Your AI should pick up.

**For when your PC is off:** in Twilio, go to **Phone Numbers**, then your number, then **Voice Configuration**. Under **Primary handler fails**, pick a TwiML Bin with this in it, so callers get a voicemail beep instead of an error:

```xml
<Response><Say>Hi, leave a message after the beep.</Say><Record maxLength="180"/></Response>
```

## 8. Forward your missed calls (free)

On Mint Mobile, unanswered calls can forward to your Twilio number. From your phone's dialer:

- To turn it on, dial `**61*1XXXXXXXXXX#` (your Twilio number with a 1 in front), then press call.
- To turn it off, dial `##61#`.

Check the exact codes on [Mint's call forwarding page](https://www.mintmobile.com/help/how-to-turn-on-off-call-forwarding/) if those don't work. Forwarded calls use your Mint minutes, which are unlimited.

Who gets the AI: by default, only people synced in text-bridge (`CT_ANSWER=contacts`). Everyone else gets your voicemail greeting, spoken in your cloned voice. The AI won't pretend to be human if someone sincerely asks, and it won't agree to plans or money on your behalf.
