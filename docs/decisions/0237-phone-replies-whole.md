# 0237: the phone shows a typed reply whole

The owner, 2026-12-13: the phone cut Alfred's typed replies short, ending
"(Shortened here. The full reply is in the dashboard chat.)", even after he
had told Alfred never to shorten one and Alfred saved that as a standing rule.

Cause: decision 0019 put `phone` in `style.SHORT` at 1,200 characters, and
`estate/app.py` applied `style.for_channel` after the model had finished. The
model never saw the cut, so no rule it saved could stop it. Alfred wrote the
whole reply; code cut it on the way to the phone. A text draft shown in a
reply, and any message card longer than 160 characters (except Donna's,
decision 0230), was cut the same way.

Spec: a typed phone reply arrives whole, as plain text (the phone draws it as
text, so Markdown marks would show). A spoken reply, on a voice turn or a call
on the phone (`spoken=True`), is still cut at 600 characters, because it is
heard. Every message card (`send_message`, `draft_imessage`, `draft_whatsapp`,
`send_imessage`) carries the whole body, from any sender. Files:
`estate/runtime/style.py`, `estate/app.py`, `estate/runtime/approvals.py`,
`estate/ops/phone.py` (docstring), evals.

Done means: `evals/deterministic/test_phone_full_reply.py` passes: a
3,000-character typed phone reply arrives whole with no SHORTENED marker; a
voice reply and a spoken phone reply are capped; each message card carries the
whole body; the phone draws a long reply with no slice or clamp.

## Chosen

- `SHORT = {"voice": 600}`, and a new `PLAIN = {"phone"}`: plain text, never cut.
- `for_channel(text, channel, spoken)`: a spoken turn uses the voice cap
  whatever its channel. A call on the phone runs as source `phone` (decision
  0028), so without this flag a call would lose its cap.
- `approvals.SENDERS`: the four message tools are never cut at `SUMMARY_MAX`.

## Why

A cut made after the model is one the owner's rules cannot reach, and a reply
read on a screen scrolls. Only a spoken reply has a reason to be short, and the
spoken prompt (decision 0032) already asks for that; the cap stays as the
safety net. A spoken call on the phone now gets 600 characters, the voice cap,
not the old phone 1,200.

## Second choice

Render the Markdown in the phone chat instead of `plain()`. It would keep
headings and bold, but it needs an HTML renderer with escaping in `phone.js`
and new styles in `phone.css`, which another job holds today. `plain()` is
already tested and safe as text.

## Left open

- The phone's approval card body (`.ph-card-b` in `phone.css`) is clamped to
  two lines until opened; `phone.css` was held by job 61, so it is untouched here.
