# 0157: Donna and Gordon speak in their own voices, behind Mr Nair's consent button

## Frame

Donna (agent `oracle`) and Gordon (agent `gordon`) each get a cloned voice, on
the phone and on the dashboard. Donna's reference is
`<home>/agents/oracle/voice/ref.wav` and `ref.txt`, recorded by Bea; Gordon's
is `<home>/agents/gordon/voice/ref.wav` and `ref.txt`, recorded by Finn. Neither
voice speaks a line until Mr Nair presses the consent button that names the
speaker, which writes `voice/RECORDED_WITH_CONSENT.txt` with his click and the
time. No code writes that marker on its own. Fox's voice behaves exactly as it
did.

Files:

- `estate/runtime/fox_voice.py`: `folder` takes the agent; `env_for` resolves
  "donna", "oracle" and "gordon"; `consent` and `peer_status` are new.
- `estate/ops/dashboard.py`: `GET /api/voice/oracle`, `/api/voice/gordon`
  (status), `GET /api/voice/oracle/ref`, `/api/voice/gordon/ref` (the
  reference, for the owner to hear), `POST /api/voice/consent`.
- `estate/ops/static/views/indepth.js`: a voice block on the Library (Donna)
  and the Precinct (Gordon).
- `estate/ops/static/phone/peers.js`, `donna.js`, `gordon.js`: play buttons on
  the readout and on each chat reply.
- Evals: `test_peer_voice.py`, route pins, view and phone source checks.

Done means: a peer's line is refused without the marker; with it, the speech
settings name the agent's own ref.wav and transcript; `test_fox_voice.py`
passes unchanged; the consent write happens only on an owner request; the
dashboard shows the reference, its transcript, a play control, the button and
"ready" or "waiting for consent"; the phone has play buttons. All offline, with
the speech call mocked.

## Chosen

The smallest change to `fox_voice`: `folder(home, agent=FOX)`, and one branch
in `env_for` before the "no voice called" refusal that sends a peer's name to
`peer_env`. Fox's branch, his marker (`RECORDED_BY_OWNER.txt`), his check and
his messages are untouched. A peer has a different marker,
`RECORDED_WITH_CONSENT.txt`, because the speaker is not the owner: the owner
vouches that someone else agreed. The speak endpoint, `speak_reply`, already
calls `env_for` for any named voice, so it needs no change, and its 409 for a
refusal carries the plain message to the phone and the page.

`consent(home, agent, by_owner)` refuses unless `by_owner` is true. Only the
dashboard's POST handler passes true, because that request is the owner's
click. It never overwrites an existing marker.

Call Donna is not built: the call path (`PHC.agent` in phone.js and
`startCall` in call.js) is clamped to Alfred or Fox, and a second voice there
needs new plumbing. The play buttons use the existing speak path only.

## Why

The brief asks for the smallest change and Fox byte for byte the same. One
branch in `env_for` gives every surface the new voices at once, since the
phone and the dashboard already pass `voice` through to it.

## Second choice

A separate `peer_voice.py` module with its own `env_for`, called from
`speak_reply`. Cleaner apart, but it touches the speak endpoint and leaves two
places that resolve a voice name. Rejected for the larger diff.

## Unsure

- Serving `ref.wav` on the dashboard plays the reference clip itself.
  Decision 0152 keeps the clip out of generated speech; hearing the reference
  on purpose, on the owner's own page, is what the brief asks for.
- The transcript in `ref.txt` is shown as it is; it was not checked by ear.
