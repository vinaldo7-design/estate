"""/record on, /record off: the training record's off switch (decision 0003).

The switch is one line, ESTATE_RECORD, in the .env the settings page writes.
/record writes that line, sets it for this process, and returns the reply the
chat shows. The caller sets the live agent's `settings.record` too, so the
next turn follows it without a restart. Nothing already recorded is touched.
"""

from __future__ import annotations

import os

from estate.config import env_write_path, load_settings

USAGE = "Type `/record off` to stop keeping the training record, or `/record on` to start again."
ON = ("Recording is on. Each turn is kept in the training record, in {folder}. "
      "Type `/record off` to stop.")
OFF = ("Recording is off. New turns are not kept in the training record. What is already "
       "in {folder} stays there. Type `/record on` to start again.")


def is_on() -> bool:
    return load_settings().record


def switch(arg: str) -> tuple[bool | None, str]:
    """(the new state, or None when nothing changed, and the reply)."""
    folder = load_settings().home / "corpus"
    word = (arg or "").strip().lower()
    if not word:
        return None, (ON if is_on() else OFF).format(folder=folder)
    if word not in ("on", "off"):
        return None, USAGE
    on = word == "on"
    from dotenv import set_key

    path = env_write_path()
    set_key(str(path), "ESTATE_RECORD", "1" if on else "0")
    os.environ["ESTATE_RECORD"] = "1" if on else "0"
    reply = (ON if on else OFF).format(folder=folder)
    return on, f"{reply} (Saved as ESTATE_RECORD={'1' if on else '0'} in {path}.)"
