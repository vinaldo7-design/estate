# 0053: Audit cut 3 of 3, keep one voice

**Date:** 2026-12-09

## Why

The 2026-12-09 audit scored leanness 5 of 10. Alfred could speak in three
engines: macOS `say` (the default for `alfred voice`), Kokoro-82M (the
`voice-neural` extra, which pulls about 2 GB of torch) and the Qwen3-TTS clone
of the owner's chosen voice on a local MLX-Audio server (`ALFRED_TTS=mlx`,
`scripts/voice_server.sh`). The phone page had a fourth: the browser's own
`speechSynthesis`, used whenever the Mac's voice was off. The dashboard and
phone calls use the clone. The owner said yes to this cut in his own words on
2026-12-09: "yeah remove the arenas and do the other cuts".

Spec: keep the clone only. Remove `say` (with `_best_say_voice` and
`ALFRED_VOICE`), Kokoro (with the `voice-neural` extra) and the phone's
`speechSynthesis` voice. There was no F5 path in the code to remove. Where the
clone used to fall back to another engine, show the reply as text and say the
voice is off. Files: `estate/gateway/voice.py`, `estate/ops/dashboard.py` (the
409 wording), `estate/ops/phone.py`, `estate/ops/static/phone/phone.js`,
`pyproject.toml`, the docs that describe the engines, and their evals.

Done means: no code path speaks with anything but the clone, a deterministic
eval pins what happens when the voice is unavailable on each surface, and
`make eval` is green.

## Chosen

`ALFRED_TTS=mlx` stays the one switch, so the owner's `.env` keeps working
unchanged. Any other value, including a leftover `say` or `kokoro`, means the
voice is off.

What happens now when the voice is unavailable:

- **`alfred voice`** (the Mac's own gateway): the reply is always printed
  first. If `ALFRED_TTS` is not `mlx`, nothing is spoken and one line says
  "(voice is off: set ALFRED_TTS=mlx to hear replies)" the first time. If the
  server is not answering, nothing is spoken and the line says "(voice is off:
  the voice server is not answering ...)". No other engine is tried. A bad
  setting (no clip, a server off this Mac) still stops it at start.
- **The dashboard call and chat** (`/api/voice/speak`): unchanged. 409 when
  the voice is off, now worded "Voice is off. Set ALFRED_TTS=mlx.", 503 when
  the server is down. The page shows the reply and the hint says why, once.
- **The phone call** (`/phone/api/voice/speak`): the browser's own voice is
  gone. When the Mac answers 409 the call stops asking for the rest of the
  call; a 503 or a failed request is tried again on the next line. Either way
  the line is added to the caption, so the whole reply stays readable, and the
  hint line says "Voice is off. The reply is shown as text." after a 409, or
  "That line is shown as text. The voice is tried again on the next one." after a slow or
  failed line (decision 0276). Once the Mac has
  said 409, a reply keeps the mic open (nothing will play, so there is no
  reason to release it), and a reply shown as text waits out no echo tail: the
  floor is his at once. The empty `speechSynthesis` warm-up in the call's
  opening tap is gone too.
- **`alfred voice` with a clip moved after start:** said as "(voice is off:
  ...)", never a crash.

## Why

One voice is the one the owner chose and the one the calls already use. The
other two were upstream defaults nobody heard any more, and the phone's
browser voice was a second, unasked-for voice that also played over the mic.
A plain text reply with a clear note is honest about what failed and costs no
engine.

## Second choice

Keep macOS `say` as a silent-failure fallback for `alfred voice` only, since it
needs no install. Rejected: it is a second engine with its own voice picker and
its own setting, which is what the audit counted, and it hides a down server
behind a different voice.

## Gaps

- The `.env.example` `say` and Kokoro block and the `uv.lock` refresh were
  done by hand in a follow-up commit: the workshop may not edit that file or
  run `uv`.
- No browser test ran here (no node or Playwright); the phone's voice-off path
  is pinned by tests that read `phone.js`.
