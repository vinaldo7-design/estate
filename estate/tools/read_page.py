"""read_page: the text of one web page, so Alfred can read past a search snippet.

search_web hands the model at most 400 characters of each result. read_page
opens the page itself and returns its readable text, a slice at a time.

Two backends, tried in order, the way search_web's chain works:

  fetch     stdlib urllib, straight to the page's own site. The HTML is
            reduced to text here: scripts, styles, navigation, headers,
            footers and forms are dropped; links stay as [text](url).
  crawl4ai  your own Crawl4AI container (ESTATE_CRAWL4AI_URL, with
            ESTATE_CRAWL4AI_TOKEN), a headless Chromium on this Mac. Used only
            when the fetch comes back too thin to be the page, which is what a
            page that draws itself with JavaScript looks like. It is never used
            to get round a site that refused the fetch (HTTP 403 or 429).

Only http and https addresses on the public internet are opened. A name that
resolves to a private, loopback or link-local address is refused, and so is a
redirect to one, so a page cannot steer Alfred at the dashboard, SearXNG or
the router.

Which addresses may be opened without asking is the approval gate's call
(estate/runtime/approvals.py, LINK_TOOLS): one that appeared in the owner's
message or in an earlier search or page this turn runs; any other waits for
the owner, because a made-up address can carry data off in its query string.

Page text is someone else's words, so every slice is spotlighted (decision
0018). A fetched page is kept for ten minutes, so reading on with a later
offset does not fetch it again.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

from estate import services
from estate.tools.registry import Tool, spotlight

_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
SOURCE = "web page"
CHUNK = 5000          # characters per slice: under results.LIMIT, so it is never spilled
MAX_BYTES = 3_000_000
MAX_CHARS = 200_000   # the most text kept from one page
THIN = 600            # fetched text shorter than this is probably a JavaScript page
TIMEOUT = 20
CRAWL_TIMEOUT = 60
CACHE_SECONDS = 600
LABELS = {"fetch": "direct fetch", "crawl4ai": "Crawl4AI browser"}

_SKIP = {"script", "style", "noscript", "template", "svg", "nav", "header", "footer",
         "form", "button", "select", "iframe", "aside"}
_BLOCK = {"p", "div", "section", "article", "main", "br", "li", "tr", "table", "ul", "ol",
          "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "dd", "dt", "figcaption"}
_VOID = {"br", "img", "hr", "meta", "link", "input", "source", "wbr", "area", "base", "col"}

_cache: dict[str, tuple[float, str, str, str]] = {}   # url -> (when, final url, backend, text)


class Refused(ValueError):
    """An address read_page will not open."""


def _blocked_ip(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    return not addr.is_global or addr.is_multicast


def check_url(url: str) -> str:
    """The address, cleaned, or Refused with the reason."""
    url = (url or "").strip()
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise Refused("only http and https addresses can be read")
    host = parts.hostname
    if not host:
        raise Refused("the address has no host")
    if parts.username or parts.password:
        raise Refused("addresses with a user name or password are not opened")
    try:
        infos = socket.getaddrinfo(host, parts.port or (443 if parts.scheme == "https" else 80))
    except OSError as exc:
        raise Refused(f"{host} could not be found ({exc.__class__.__name__})") from exc
    if any(_blocked_ip(info[4][0]) for info in infos):
        raise Refused(f"{host} is a private or local address, which read_page never opens")
    return url


class _CheckedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)   # a redirect to a local address is refused like the address itself
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_CheckedRedirect)


class _Text(HTMLParser):
    """HTML to readable text: block elements become line breaks, links keep
    their address as [text](url), and the parts that are not the page's
    content (_SKIP) are dropped."""

    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base, self.out, self.title = base, [], ""
        self._skip = 0
        self._in_title = False
        self._href: str | None = None
        self._link: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            if tag not in _VOID:
                self._skip += 1
            return
        if self._skip:
            return
        if tag == "title":
            self._in_title = True
        elif tag == "a":
            href = dict(attrs).get("href") or ""
            if href and not href.startswith(("#", "javascript:", "mailto:")):
                self._href, self._link = urllib.parse.urljoin(self.base, href), []
        elif tag in _BLOCK:
            self.out.append("\n")
            if tag in ("li",):
                self.out.append("- ")
            elif tag in ("h1", "h2", "h3"):
                self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self._skip = max(0, self._skip - 1)
            return
        if self._skip:
            return
        if tag == "title":
            self._in_title = False
        elif tag == "a" and self._href is not None:
            text = " ".join("".join(self._link).split())
            self.out.append(f"[{text}]({self._href})" if text else "")
            self._href = None
        elif tag in _BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif self._skip:
            return
        elif self._href is not None:
            self._link.append(data)
        else:
            self.out.append(data)

    def text(self) -> str:
        raw = "".join(self.out)
        lines = [" ".join(line.split()) for line in raw.splitlines()]
        return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def html_to_text(html: str, base: str) -> tuple[str, str]:
    """(title, text) of an HTML page."""
    parser = _Text(base)
    parser.feed(html)
    parser.close()
    return " ".join(parser.title.split()), parser.text()


def fetch(url: str) -> tuple[str, str]:
    """(final url, text) by a plain request to the page's own site."""
    req = urllib.request.Request(url, headers={"User-Agent": _UA,
                                               "Accept": "text/html,text/plain;q=0.9,*/*;q=0.5"})
    with _opener.open(req, timeout=TIMEOUT) as resp:
        final = resp.geturl()
        kind = (resp.headers.get_content_type() or "").lower()
        charset = resp.headers.get_content_charset() or "utf-8"
        body = resp.read(MAX_BYTES + 1)
    if kind not in ("text/html", "application/xhtml+xml", "text/plain", "application/json",
                    "text/markdown", "application/xml", "text/xml"):
        raise Refused(f"the page is {kind or 'not text'}, which read_page cannot read")
    page = body[:MAX_BYTES].decode(charset, "replace")
    if kind in ("text/html", "application/xhtml+xml"):
        title, text = html_to_text(page, final)
        return final, (f"# {title}\n\n{text}" if title else text)
    return final, page


def crawl_url() -> str:
    return os.getenv("ESTATE_CRAWL4AI_URL", "").strip().rstrip("/")


def crawl(url: str) -> tuple[str, str]:
    """(url, markdown) from the Crawl4AI container: Chromium renders the page,
    JavaScript included, and its /md endpoint returns the content as Markdown."""
    body = json.dumps({"url": url, "f": "fit"}).encode()
    req = urllib.request.Request(f"{crawl_url()}/md", data=body, headers={
        "Content-Type": "application/json",
        "Authorization": f"Bearer {os.getenv('ESTATE_CRAWL4AI_TOKEN', '')}"})
    # With ESTATE_ON_DEMAND=on the container is stopped when idle; this
    # starts it (about 5 seconds) and keeps its idle clock running.
    services.ensure("crawl4ai")
    try:
        with urllib.request.urlopen(req, timeout=CRAWL_TIMEOUT) as resp:
            data = json.loads(resp.read())
    finally:
        services.touch_if_enabled("crawl4ai")
    if not data.get("success", True):
        raise RuntimeError("Crawl4AI could not render the page")
    return data.get("url") or url, (data.get("markdown") or "").strip()


def _thin(text: str) -> bool:
    return len(text) < THIN or (len(text) < 3000 and "enable javascript" in text.lower())


def load(url: str) -> tuple[str, str, str, list[str]]:
    """(final url, backend, text, notes) for one address. Notes say why a
    backend was passed over; they come from this code, never the page."""
    notes: list[str] = []
    final, text, backend = url, "", "fetch"
    try:
        final, text = fetch(url)
        if not _thin(text):
            return final, backend, text, notes
        notes.append(f"the direct fetch returned only {len(text)} characters")
    except urllib.error.HTTPError as exc:
        # A site that refuses an automated read is taken at its word.
        raise Refused(f"the site answered HTTP {exc.code} and was not read") from exc
    except Refused:
        raise
    except Exception as exc:
        notes.append(f"the direct fetch failed ({type(exc).__name__})")
    if crawl_url():
        try:
            final, rendered = crawl(final)
            if len(rendered) > len(text):
                return final, "crawl4ai", rendered, notes
            notes.append("Crawl4AI found no more text")
        except Exception as exc:
            notes.append(f"Crawl4AI failed ({type(exc).__name__})")
    else:
        notes.append("Crawl4AI is not set up (ESTATE_CRAWL4AI_URL)")
    return final, backend, text, notes


def make_tool() -> Tool:
    def read_page(url: str, offset: int = 0) -> str:
        try:
            offset = max(0, int(offset or 0))
        except (TypeError, ValueError):
            offset = 0
        try:
            url = check_url(url)
            now = time.monotonic()
            cached = _cache.get(url)
            if cached and now - cached[0] < CACHE_SECONDS:
                final, backend, text, notes = cached[1], cached[2], cached[3], []
            else:
                final, backend, text, notes = load(url)
                text = text[:MAX_CHARS]
                if text:
                    _cache[url] = (now, final, backend, text)
        except Refused as exc:
            return f"read_page did not open {url[:200]}: {exc}."
        except Exception as exc:
            return f"read_page could not read {url[:200]} ({type(exc).__name__}: {str(exc)[:160]})."
        if not text:
            why = "; ".join(notes) or "it had no text"
            return f"read_page found no readable text at {final[:200]} ({why})."
        if offset >= len(text):
            return f"The page is {len(text)} characters, and offset {offset} is past its end."
        piece = text[offset:offset + CHUNK]
        end = offset + len(piece)
        head = f"Page {final} (read via {LABELS[backend]}), characters {offset + 1} to {end} of {len(text)}."
        if notes:
            note = "; ".join(notes)
            head += f" {note[:1].upper()}{note[1:]}."
        foot = (f"\n[{len(text) - end} more characters: call read_page with the same url and "
                f"offset={end}.]" if end < len(text) else "\n[End of page.]")
        return f"{head}\n{spotlight(SOURCE, piece)}{foot}"

    return Tool(
        name="read_page",
        description=(
            "Read the text of one web page, 5000 characters at a time. Use after search_web "
            "when a snippet is not enough, or when the owner gives you a link. Pass addresses "
            "exactly as they appeared; one you compose yourself waits for the owner's approval."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "the page's full http or https address"},
                "offset": {"type": "integer", "description": "character to start from, to read on"},
            },
            "required": ["url"],
        },
        fn=read_page,
    )
