# 0269: each phone face shows only its own agent's approvals

Date: 2026-12-15

The owner, on Donna's page: Fox's ship card for PR 221, "NEEDS YOU 7
approvals" and "7 WAITING". The shared card, the counts and the Files sheet
read every pending request, whatever face was open; only Donna's texts were
kept off Alfred's card. A tall card also hid its Approve and Decline row.

Spec: `phOwner(r)` in phone.js decides whose a waiting request is, once:
Fox for `merge_pr` and `pass_to_fox`, else the signer (`args.agent`: oracle
is Donna, fox is Fox), else Alfred. Gordon owns none. `phPendingFor(face)`
is the one list; the card, Next, Shelve, the swipe (it reads the card's id),
the header's NEEDS YOU and N WAITING, the Files count and sheet, Fox's merge
id and the tab badges all read it. The Estate face lists everyone's, and its
badge says "waiting across everyone". donna.js's `selWaiting` uses
`phOwner` too. The card's Approve and Decline row sticks to the bottom of
the card's scrolling box, so it is never cut off.

Left as it was: on a call, Alfred still reads aloud any waiting ask
(`phNextAsk`), whoever's it is; a call is the whole house's.

Files: estate/ops/static/phone/phone.js, donna.js, phone.css;
evals/deterministic/test_phone_approvals_by_owner.py, test_phone_donna.py.

Done means: Fox's merge card is on no face but Fox's and the Estate's;
Donna's text is not on Alfred's; each face's count equals its own cards.

## Chosen

One owner function in the phone, from the tool name and the signer the Mac
already sends.

## Why

The rows already carry the tool and `args.agent`; no new server field or
route is needed, and every count and list going through one function means
they cannot disagree.

## Second choice

An `owner` field set by the Mac in `/phone/api/approvals`. Cleaner for other
clients, but a server change and a payload change for a display rule only
the phone uses today.
