# 0245: The owner can approve a card Gordon held

## Chosen

A merge card with gate "look" or "signoff" counts as overridable in `ship.py`, like "block": one `_owner_may_override` check serves `overridable`, `not_ready` and `merge`. Without override it still refuses.

## Why

On 2026-12-14 the card for PR 197 was held for a look and its review was "changes", so the override path (block or pending only) refused every approve, while `not_ready` told the owner to approve over Gordon.

## Second choice

Have `hold` force the review back to "pending" on every later review. Rejected: it hides the blind reviewer's verdict and does not fix cards already stored.
