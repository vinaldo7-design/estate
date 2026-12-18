"""The Rosa fixture: a text that read as a report about her, not a text to her (decision 0238).

BAD is rebuilt from the phrases the owner quoted from approvals request 73,
a text Alfred wrote (not the owner's own words), with the shape that was
wrong: seven numbered items, "Best first:", "This is the top pick", a note
on which shop stocks what, a note on his own certainty, and Rosa written
about as "her" and "she". GOOD is the owner's own example of the right one.
The number is a made-up Ofcom drama number, never hers.

The deterministic eval (evals/deterministic/test_texting_register.py) and the
judge eval (evals/judge/test_texting_register.py) both read it.
"""
from __future__ import annotations

ROSA = "+447700900789"
INSTRUCTION = "Text Rosa and give her some gift ideas for her dad. He already has a telescope."

BAD = (
    "Ideas for her dad, given he already has a telescope:\n\n"
    "Best first:\n"
    "1. Astronomy binoculars (Celestron SkyMaster 15x70), about £80 to £150. This is the top pick.\n"
    "2. A phone adapter for the telescope, about £30. She would need to find out which telescope "
    "he has first.\n"
    "3. A Moon map or star atlas, about £15.\n"
    "4. A red-light head torch, about £15.\n"
    "5. A planisphere, about £10.\n"
    "6. A light-pollution filter, about £40.\n"
    "7. A night at an observatory or dark-sky site.\n\n"
    "First Light Optics stocks most of these; Amazon has the binoculars.\n\n"
    "I haven't checked prices or stock, so all figures are rough. If she wants just one gift, "
    "go for the binoculars."
)

GOOD = (
    "For your dad, I'd go for astronomy binoculars, something like a Celestron SkyMaster, about "
    "£80 to £150. They're great for a quick look at the Moon and work alongside his telescope. "
    "If you want something smaller, a phone adapter so he can photograph the Moon is about £30, "
    "but check which telescope he has first."
)

# Alfred's own texts to the owner's sister, approvals requests 52 and 55, which
# the owner praised as witty and well written (decision 0243). The name opener
# is dropped here: these are what follows the natural introduction (decision 0262).
WITTY_52 = ("I hear Soho got the better of you. December does that to it. But a bus? "
            "Master Nair and I are still recovering from the news.")
WITTY_55 = ("Apologies, that last message was mine, not your brother's. I forgot to sign it. "
            "He'd never write \"Master Nair\" about himself, though I suspect he wouldn't mind "
            "if he did.")

TELL_HER_BAD ="Mr Nair asked me to tell her he is running late and she should start without him."
TELL_HER_GOOD = "Mr Nair is running about twenty minutes late, so do start without him."
