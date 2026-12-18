# 0063: Send to Alfred, from the share sheet and from Siri

**Date:** 2026-12-09

Rank 1 of the owner's second-you list (2026-12-09): share a link, some text
or a picture from any iPhone app straight to Alfred, and talk to him through
Siri, without opening the phone app.

## What it does

Two new routes on the phone door (decision 0009), behind the same per-phone
key, matched in dashboard.py and worked in estate/ops/phone.py:

- `POST /phone/api/share` takes `{url}`, `{text}`, `{image}` (base64) or
  `{data}` (base64 of whatever the share sheet held, sniffed). It answers
  202 at once and runs the turn in the background as source "phone", so the
  share sheet closes. The reply lands in the chat like any phone turn.
- `POST /phone/api/ask` takes `{message}` and answers `{reply}` as JSON when
  the turn ends, for a Shortcut that cannot read the chat's event stream.

The shared content is someone else's: estate/gateway/share.py builds the
turn's message as one line from the owner ("Vinay shared this from his
phone") and the content inside the spotlight markers (decision 0018) from
source "the owner's share sheet". That marker then does three things:

1. The approval gate counts the turn as tainted from its first step
   (source "shared", decision 0015): a send or a memory write asks first.
   read_page is not outbound, so the shared link itself still opens at once.
2. Consolidation treats a batch holding a shared message as third-party
   (decision 0021): a fact only the shared text supports waits for the owner.
   The shared message is not counted as his words, so it cannot vouch for a
   fact lifted from it.
3. The writing-style profile (0062) never counts a shared message as his
   writing.

Caps: a request body over 12 MB is refused with 413 before it is read; an
image over 8 MB decoded is 413; a URL over 2,048 characters is 400; text over
6,000 characters is cut there, and the message says so. An image is saved in
`<home>/shared/` (Alfred's own store) and the message names the file: the
loop is text-only, so Alfred is told plainly he cannot see it.

`scripts/share_shortcuts.py` writes two unsigned Shortcut files: "Send to
Alfred" (share sheet: base64 the input, POST to /phone/api/share) and
"Alfred" (dictate, POST to /phone/api/ask, speak the reply). The key is a
placeholder Text action the owner fills in on the phone, so no key is ever
written to a file. Signing is `shortcuts sign`, a documented step on the Mac:
there is no alarm Shortcut on this branch to copy.

Done means: evals for key required, the size caps, the third-party marking
(message, taint, consolidation, writing style), the routes pinned, the
Shortcut files parse with the right endpoints and no key, and
docs/integrations.md has the install steps.

## Chosen

Two thin routes on the existing phone door, the shared content spotlighted in
the message, and the marker read by the gate, consolidation and the style
profile.

## Why

The phone door already has the key, the revoke, the tunnel and the trust
level ("owner-phone"). Spotlighting is how every other piece of someone
else's text reaches the model, and putting the marker in the message means the
plan route and the API route, which share the Gate, both see it without a new
argument threaded through Alfred.respond.

## Second choice

A `shared=True` argument through chat_stream and Alfred.respond into the
Gate. More explicit, but four signatures change and the marker is still
needed in chat_log for consolidation to see it later. Reading images with a
vision model was also left for later: the loop sends text only today.
