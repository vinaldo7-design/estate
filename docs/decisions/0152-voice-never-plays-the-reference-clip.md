# 0152: Alfred's voice never plays the reference clip

Date: 2026-12-11. Built by Fox with the build tree, on the owner's report of 14:24 SGT.

## Frame

On a phone call at about 14:07 to 14:10 SGT Alfred's voice stuttered and then played the owner's reference clip aloud. The voice server log shows two `POST /v1/audio/speech` requests in flight at once, although it runs with `--tts-max-batch-size 1`: the phone page fetches two lines ahead (`PH_AHEAD = 2`) and the Mac call page fetches ahead too, and the dashboard's server is threaded, so two `cloned_speech` calls reach the MLX server together. A voice-clone model whose state is mixed up between two streams is known to stutter and then continue its prompt, which is the reference clip.

Files: `estate/gateway/voice_guard.py` (new: the checks), `estate/gateway/voice.py` (the lock, the retry, the refusal), `estate/ops/dashboard.py` (a refused line is a 503 the page already shows as text), and their evals.

Done means: the server never sees two speech requests at once from one Estate process; a line whose audio holds the reference clip, or runs far longer than its text could take, is refused, tried once more with another seed, and on a second refusal raises, so no client ever receives it; each refusal is a `voice_refused` line in the trace; and a normal line passes unchanged.

## Chosen

- **One process-wide lock around the request.** `cloned_speech` holds a `threading.Lock` from the POST until the reply is read. Lines fetched ahead still queue on the Mac, so the pages need no change and keep their head start.
- **A guard on every line before it is returned.** The 20 ms loudness envelope (dB per frame) of the output is compared, sliding, with the clip's: the clip is cut into 1.5 s pieces starting every 0.375 s, so any stretch of the clip about 1.9 s long holds a whole piece wherever it was cut (Gordon's finding on PR 121: fixed 2 s pieces from the start missed shorter or straddling bursts), and each is slid across the output; a Pearson correlation of 0.95 or more at any offset is a match. Envelopes per 20 ms frame make the comparison blind to sample rate and level. Stdlib only.
- **A length bound for the stutter.** A line longer than 4 s plus 0.12 s per character of its text (about half normal speaking speed) is refused.
- **Audio the guard cannot read is refused.** An answer that is not 16-bit PCM WAV cannot be checked, so it is not sent. The reference clip may be 8, 16, 24 or 32-bit PCM; a clip the guard cannot read (or a missing one) refuses every line as `reference_unreadable`, so the check fails closed rather than being skipped.
- **Retry once with another seed, then raise.** `VoiceRefused` is an `OSError`, so every caller that already shows the text when the server is down does so here too; the dashboard names it.

## Why

The lock removes the cause; the guard makes the outcome impossible whatever the cause, which is what the owner asked for. A loudness envelope is cheap in pure Python and the clip's own shape is distinctive over 1.5 s (no false match on 60 unrelated synthetic lines).

## Second choice

Set `PH_AHEAD` to 0 and stop the pages fetching ahead. It removes the overlap on those two pages only, adds a gap between every line, and leaves the dashboard, `estate voice` and Fox's voice free to overlap; and it gives no guarantee about the clip.

## Unsure

The 0.95 threshold and the length bound are set from reasoning, not from a corpus of real lines; the guard has run only on synthetic audio in the evals.

**Floor accepted (2026-12-11, 16:19 SGT).** Gordon held that a stretch of the clip shorter than about 1.9 s can still pass, against the brief's "never". Mr Nair accepted that floor ("accept the floor"): the whole-clip playback that happened is caught, and a lower floor risks refusing ordinary lines.
