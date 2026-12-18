"""Send to Alfred: what the iPhone share sheet sends, as one turn's message (decision 0063).

The phone door's /phone/api/share hands its body to `message()`. Whatever was
shared (a link, some text, a picture) is someone else's, so it goes into the
message inside the spotlight markers (decision 0018) from SOURCE. The marker
is how the rest of Alfred knows a message carries shared content:

  - approvals.Gate counts the turn as tainted from its first step (0015);
  - consolidation holds a fact only the shared text supports (0021);
  - the writing-style profile never counts it as the owner's writing (0062).

Nothing here runs a turn or reads the network. An image is saved under
<home>/shared/, Alfred's own store, and the message names the file.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
from datetime import datetime
from pathlib import Path

from estate.tools.registry import spotlight, spotlight_head

SOURCE = "the owner's share sheet"
HEAD = spotlight_head(SOURCE)

MAX_BODY = 12 * 1024 * 1024    # bytes of request body, refused before it is read
MAX_IMAGE = 8 * 1024 * 1024    # bytes of a decoded image
MAX_URL = 2048                 # characters
MAX_TEXT = 6000                # characters kept; door.MAX_CHARS is 8000 for the whole message

_URL = re.compile(r"^https?://\S+$", re.IGNORECASE)
# the first bytes of each picture format an iPhone shares, and its extension
_IMAGES = ((b"\xff\xd8\xff", "jpg"), (b"\x89PNG\r\n\x1a\n", "png"), (b"GIF8", "gif"))


class Refused(ValueError):
    """A share that cannot become a turn, with the HTTP status to answer."""

    def __init__(self, status: int, text: str):
        super().__init__(text)
        self.status = status


def is_shared(text: str) -> bool:
    """True when this message carries shared content."""
    return HEAD in (text or "")


def image_kind(raw: bytes) -> str:
    """The picture format of `raw` ("jpg", "png", "gif", "webp", "heic"), or ""."""
    for magic, ext in _IMAGES:
        if raw.startswith(magic):
            return ext
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "webp"
    if raw[4:8] == b"ftyp" and raw[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"hevc"):
        return "heic"
    return ""


def _decode(value) -> bytes:
    try:
        return base64.b64decode(str(value or ""), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise Refused(400, "That is not base64.") from exc


def _save_image(home: Path, raw: bytes, ext: str) -> Path:
    folder = Path(home) / "shared"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = folder / f"{stamp}-{hashlib.sha256(raw).hexdigest()[:8]}.{ext}"
    path.write_bytes(raw)
    return path


def _link(url: str) -> str:
    if len(url) > MAX_URL:
        raise Refused(400, f"That link is {len(url):,} characters, over the {MAX_URL:,} allowed.")
    return ("Vinay shared a link from his phone. Look at what it is and tell him "
            "in a line or two; read_page may open it.\n" + spotlight(SOURCE, url))


def _text(text: str) -> str:
    cut = ""
    if len(text) > MAX_TEXT:
        cut = f" It was {len(text):,} characters; only the first {MAX_TEXT:,} are here."
        text = text[:MAX_TEXT]
    return (f"Vinay shared this text from his phone.{cut} Tell him in a line or two "
            "what it is, and ask what he wants done with it if that is not clear.\n"
            + spotlight(SOURCE, text))


def _image(home: Path, raw: bytes, ext: str) -> str:
    if len(raw) > MAX_IMAGE:
        raise Refused(413, f"That picture is {len(raw):,} bytes, over the {MAX_IMAGE:,} allowed.")
    path = _save_image(home, raw, ext)
    return ("Vinay shared a picture from his phone. It is saved on the Mac, and you "
            "cannot see pictures: say where it is and ask what he wants done with it.\n"
            + spotlight(SOURCE, f"{ext.upper()} image, {len(raw):,} bytes, saved at {path}"))


def message(payload: dict, home: Path) -> str:
    """The turn's message for one share. Raises Refused with the status to send."""
    if payload.get("url"):
        return _link(str(payload["url"]).strip())
    if payload.get("text"):
        return _text(str(payload["text"]).strip())
    if payload.get("image"):
        raw = _decode(payload["image"])
        ext = image_kind(raw)
        if not ext:
            raise Refused(400, "That is not a JPEG, PNG, GIF, WebP or HEIC picture.")
        return _image(home, raw, ext)
    if payload.get("data"):
        # the Shortcut sends whatever the share sheet held, base64'd: sniff it
        raw = _decode(payload["data"])
        if ext := image_kind(raw):
            return _image(home, raw, ext)
        try:
            text = raw.decode("utf-8").strip()
        except UnicodeDecodeError as exc:
            raise Refused(400, "That is neither text nor a picture Alfred can keep.") from exc
        if text:
            return _link(text) if _URL.match(text) else _text(text)
    raise Refused(400, "Nothing was shared: send url, text, image or data.")
