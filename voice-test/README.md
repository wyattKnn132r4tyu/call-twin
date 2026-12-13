# Voice test (milestone 1)

One evening, $0. This finds out if an AI copy of your voice sounds like you and talks back fast enough for a phone call, on your PC. If it doesn't, we stop here having spent nothing.

You need: Windows, your NVIDIA graphics card, about 15 GB of free disk space, and a mic (your phone works too).

## 1. Set up (once, ~30 min, mostly waiting)

1. Put this `voice-test` folder somewhere simple, like `C:\call-twin\voice-test`.
2. Double-click **1-setup.bat**. If Windows says "Windows protected your PC", click **More info**, then **Run anyway**.
3. Wait until it says **Setup done**. If it says something failed, screenshot the window and send it to me.

## 2. Record your voice (~10 min)

This is the part that decides how good it sounds.

- Talk for **5 to 10 minutes**, the way you talk on the phone with a friend. Tell a story about your week, rant about something, explain a game. **Don't read anything out loud.** A clone made from reading sounds like you reading.
- Quiet room, no music or TV, mic about a hand's width from your mouth.
- Keep going without long pauses. Ums and laughs are fine; they actually help.

Easiest ways to record:
- **On the PC:** open the **Sound Recorder** app (search for it in the Start menu), hit record, talk, stop. The test finds its newest recording automatically.
- **On your phone:** use the recorder app, then send the file to your PC and drop it into the `voice-test` folder.

If you put a file in the `voice-test` folder, it uses that. Otherwise it uses your newest Sound Recorder file.

## 3. Run the test (~10-20 min the first time)

Double-click **2-run-test.bat**. It:

1. Picks three clean 8-15 second clips out of your recording.
2. Clones your voice from each clip with two model sizes (small and big) and has the clone say six phone-style lines.
3. Times how long each one takes to start talking.
4. Opens a results page in your browser.

## 4. Judge it

On the results page, play your original clip, then the clones. Everything plays at phone quality, since that's what callers hear. For each model, decide:

- **Does it sound like you?** Would your mom or a friend buy it for a short call?
- **Lag:** the page says whether the speed is fine for calls.

Then tell me which clip and model sounded most like you, and give it a 1-10. The file `results\summary.json` has all the numbers if I need them.

## Picking the clips yourself

If the automatic picks grab someone else's voice, game audio or a movie, check
`results\transcript.txt` (every line with its time) and choose 3 stretches of 8-15
seconds where it's only you talking. Then run, from the voice-test folder:

    2-run-test.bat --clips "4:10-4:24,9:02-9:15,12:30-12:44"
