"""DETERMINISTIC EVAL -- Send on a room's page and in the dock is never silent (decision 0223).

On the Manor page in Safari, Enter or Send sometimes did nothing with a long
dictated draft in the box. Three silent paths, each pinned here:

  a. Send stays pressable whenever the box holds text, whatever filled it
     (dictation and autofill fill it without an "input" event).
  b. A press while a reply is still coming shows a note where it can be seen,
     keeps the text, and sends it when the turn ends.
  c. Enter that commits a composition (isComposing, or keyCode 229) never sends.

CI has no browser: the scripts run in node against a stub DOM, and skip where
node is absent, like test_embed_chat.py.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static"
CENTRE = STATIC / "views" / "centre.js"
JS = STATIC / "js"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node not installed")

DRAFT = "Book the table for Friday,\nand tell them we are four.\nThank you."

# A stub DOM: elements record their listeners and attributes, and nothing renders.
_STUB = r"""
const vm = require("vm");
const fs = require("fs");
function el(extra){
  const e = {listeners: {}, attrs: {}, dataset: {}, style: {}, value: "", disabled: false,
    hidden: true, textContent: "", title: "", placeholder: "", tagName: "DIV",
    classList: {toggle(){}, contains: () => false, add(){}, remove(){}},
    addEventListener(t, f){ (this.listeners[t] = this.listeners[t] || []).push(f); },
    fire(t, ev){ (this.listeners[t] || []).forEach(f => f(ev || {})); },
    setAttribute(k, v){ this.attrs[k] = String(v); },
    getAttribute(k){ return k in this.attrs ? this.attrs[k] : null; },
    removeAttribute(k){ delete this.attrs[k]; },
    focus(){}, contains: () => true, querySelector: () => null, querySelectorAll: () => []};
  return Object.assign(e, extra || {});
}
const input = el({tagName: "TEXTAREA_STUB"}), send = el({textContent: "Send"});
const said = el(), form = el(), slot = el(), root = el({isConnected: false});
const parts = {'[data-ctr="chat"]': slot, ".ctr-input": input, ".ctr-send": send,
               ".ctr-said": said, ".ctr-ask": form};
root.querySelector = sel => parts[sel] || null;
const dmsg = el({tagName: "TEXTAREA_STUB"}), dsend = el({textContent: "Send"});
const ctx = {console, URL, TextEncoder, TextDecoder, setTimeout, clearTimeout,
             setInterval, clearInterval, JSON, Promise, Set, Date, Math, AbortController,
             queueMicrotask};
ctx.window = ctx;
ctx.document = {referrer: "", hidden: false, createElement: () => root, addEventListener(){},
  getElementById: id => ({dmsg, dsend})[id] || null, querySelectorAll: () => [],
  body: {dataset: {}, classList: {contains: () => false, toggle(){}}},
  documentElement: {dataset: {}}};
ctx.localStorage = {getItem: () => null, setItem(){}};
ctx.location = {origin: "http://127.0.0.1:7777"};
ctx.addEventListener = () => {};
ctx.MutationObserver = class { observe(){} };
ctx.fetch = async () => ({ok: true, status: 200, headers: {get: () => ""}, json: async () => ({})});
vm.createContext(ctx);
const tick = () => new Promise(r => setTimeout(r, 5));
const run = src => vm.runInContext(src, ctx);
"""

# centre.js with the talk-model picker it draws (views/talkpick.js), and the
# dock's globals it reads stubbed: VIEWS and lgView come from js/views.js.
_CENTRE = r"""
run(`var chatRunning = false, chatAgentNext = "", turnWatchers = [], sends = [];
  var esc = s => String(s);
  function sendChat(i){ sends.push(i.value); i.value = ""; return Promise.resolve(); }
  function autogrow(){} function lgStale(){} function lgRedraw(){}
  var VIEWS = {}; function lgView(f){ return f; }`);
run(fs.readFileSync(SETUP.talkpick, "utf8"));
run(fs.readFileSync(SETUP.centre, "utf8"));
run(`CTR_SPECS.test = {build: () => "", paint(){}};`);
const page = run(`ctrBuild("test", {who: "Alfred Pennyworth", name: "The Manor"})`);
// A browser never delivers a click to a disabled button.
const press = () => { if (!send.disabled) form.fire("submit", {preventDefault(){}}); };
const endTurn = async () => {
  run(`chatRunning = false; turnWatchers.forEach(w => w({kind: "turn_end"}));`);
  await tick();
};
"""

# The real render.js, with sendChat replaced by a recorder after it loads.
_DOCK = r"""
for (const f of SETUP.files) run(fs.readFileSync(f, "utf8"));
run(`var sends = [];
  sendChat = function(i){ sends.push(i.value); i.value = ""; return Promise.resolve(); };`);
run("wireComposer()");
"""


def _node(prelude: str, body: str, setup: dict | None = None) -> dict:
    setup = {"centre": str(CENTRE), "talkpick": str(STATIC / "views" / "talkpick.js"),
             "files": [str(JS / n) for n in ("util.js", "ui.js", "render.js")], **(setup or {})}
    program = (f"const SETUP = {json.dumps(setup)};\n{_STUB}\n"
               f"(async () => {{\n{prelude}\n{body}\n}})();")
    out = subprocess.run([NODE, "-e", program], capture_output=True, text=True,  # noqa: S603
                         timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def _centre(body: str) -> dict:
    return _node(_CENTRE, body)


def _dock(body: str) -> dict:
    return _node(_DOCK, body)


# --- a. Send is pressable whenever the box holds text ----------------------------


@needs_node
def test_text_filled_without_an_input_event_can_still_be_sent():
    """Painted with an empty box, then dictation fills it and sends no event."""
    got = _centre(f"""
    run("ctrReady")(page);
    const emptyLooks = send.getAttribute("aria-disabled");
    input.value = {json.dumps(DRAFT)};
    const disabled = send.disabled;
    press(); await tick();
    console.log(JSON.stringify({{emptyLooks, disabled, sends: run("sends"), left: input.value}}));""")
    assert got["disabled"] is False, "a disabled Send over a box holding text swallows the press"
    assert got["sends"] == [DRAFT]
    assert got["left"] == ""
    assert got["emptyLooks"] == "true", "an empty box still looks and reads as nothing to send"


@needs_node
def test_send_is_never_disabled_while_a_reply_is_coming():
    got = _centre(f"""
    input.value = {json.dumps(DRAFT)};
    run("chatRunning = true");
    run("ctrReady")(page);
    console.log(JSON.stringify({{disabled: send.disabled, looks: send.getAttribute("aria-disabled")}}));""")
    assert got == {"disabled": False, "looks": None}


@needs_node
def test_the_button_is_rechecked_on_every_way_the_box_fills():
    got = _centre("""
    console.log(JSON.stringify(Object.keys(input.listeners).sort()));""")
    for kind in ("input", "keyup", "change", "compositionend", "paste", "focus"):
        assert kind in got, kind


@needs_node
def test_after_a_paste_the_button_reads_ready():
    got = _centre("""
    run("ctrReady")(page);
    const before = send.getAttribute("aria-disabled");
    input.value = "pasted";
    input.fire("paste", {});
    await tick();
    console.log(JSON.stringify({before, after: send.getAttribute("aria-disabled")}));""")
    assert got == {"before": "true", "after": None}


# --- b. a press during a running turn is seen, kept and sent at the end ------------


@needs_node
def test_a_press_during_a_running_turn_shows_a_note_and_sends_when_it_ends():
    got = _centre(f"""
    input.value = {json.dumps(DRAFT)};
    run("chatRunning = true");
    press(); await tick();
    const during = {{sends: run("sends").slice(), kept: input.value, note: said.textContent,
                    hidden: said.hidden, title: input.title, button: send.textContent,
                    buttonTitle: send.title}};
    await endTurn();
    console.log(JSON.stringify({{during, sends: run("sends"), left: input.value,
      hidden: said.hidden, title: input.title, button: send.textContent}}));""")
    during = got["during"]
    assert during["sends"] == [] and during["kept"] == DRAFT, "his text stays in the box"
    assert during["hidden"] is False and "a reply is still coming" in during["note"]
    assert "sends when it ends" in during["note"]
    assert during["title"] == during["note"] == during["buttonTitle"], \
        "the note is also on the box and the button, where a clipped line cannot hide it"
    assert during["button"] == "Queued"
    assert got["sends"] == [DRAFT], "sent once the running turn ended"
    assert got["left"] == "" and got["hidden"] is True
    assert got["title"] == "" and got["button"] == "Send"


@needs_node
def test_emptying_the_box_drops_the_queued_send():
    got = _centre("""
    input.value = "never mind";
    run("chatRunning = true");
    press();
    input.value = "";
    input.fire("input", {});
    await endTurn();
    console.log(JSON.stringify({sends: run("sends"), button: send.textContent, hidden: said.hidden}));""")
    assert got == {"sends": [], "button": "Send", "hidden": True}


@needs_node
def test_a_queued_send_never_writes_over_a_draft_in_the_dock():
    got = _centre("""
    input.value = "from the room";
    run("chatRunning = true");
    press();
    dmsg.value = "half a thought";
    await endTurn();
    const during = {sends: run("sends").slice(), dock: dmsg.value, kept: input.value,
                    note: said.textContent, button: send.textContent};
    dmsg.value = "";
    run("ctrFlush")();   // what the one-second ctrWatch does on an open page
    await tick();
    console.log(JSON.stringify({during, sends: run("sends"), button: send.textContent}));""")
    during = got["during"]
    assert during["sends"] == [] and during["dock"] == "half a thought"
    assert during["kept"] == "from the room" and during["button"] == "Queued"
    assert "another draft" in during["note"]
    assert got["sends"] == ["from the room"] and got["button"] == "Send"


@needs_node
def test_a_page_that_lost_the_chat_does_not_stay_queued():
    got = _centre("""
    input.value = "hello";
    run("chatRunning = true");
    press();
    run("chatRunning = false");
    run("document").getElementById = () => null;
    run("ctrFlush")();
    await tick();
    console.log(JSON.stringify({queued: page.queued, button: send.textContent, note: said.textContent}));""")
    assert got["queued"] is False and got["button"] == "Send"
    assert got["note"].startswith("Not sent: this page has lost the chat")


def test_the_note_sits_above_the_send_row_not_under_the_box():
    src = CENTRE.read_text(encoding="utf-8")
    html = src[src.index("function ctrChatHtml(page)"):src.index("// ---- building, keeping")]
    assert html.index('class="ctr-said"') < html.index('class="ctr-ask-row"'), \
        "under a tall box the note was clipped out of view"


def test_an_empty_send_looks_off_without_being_disabled():
    css = (STATIC / "views" / "centre.css").read_text(encoding="utf-8")
    assert '.ctr-send[aria-disabled="true"]' in css
    assert ".ctr-send:disabled" not in css.replace(".ctr-bt:disabled,", "")
    assert "page.send.disabled" not in CENTRE.read_text(encoding="utf-8")


# Where node is absent the behaviour tests skip; these read the source instead.


def test_source_rechecks_the_button_on_each_way_the_box_fills():
    src = CENTRE.read_text(encoding="utf-8")
    body = src[src.index("function ctrBuild("):src.index("function ctrSet(")]
    for kind in ('"keyup"', '"change"', '"compositionend"', '"focus"', '"paste"'):
        assert kind in body, kind


def test_source_queues_a_press_during_a_running_turn():
    src = CENTRE.read_text(encoding="utf-8")
    send = src[src.index("async function ctrSend("):src.index("const CTR_WAITING")]
    assert "Not sent: a reply is still coming" not in src
    assert "ctrWait(page, true)" in send
    assert "ctrWait(page, true, CTR_DRAFT)" in send, "a dock draft is never written over"
    assert "turnWatchers.push(" in src and "ctrFlush" in src


def test_source_skips_a_composing_enter_in_both_composers():
    src = CENTRE.read_text(encoding="utf-8")
    body = src[src.index("function ctrBuild("):src.index("function ctrSet(")]
    assert "e.isComposing || e.keyCode === 229" in body
    render = (JS / "render.js").read_text(encoding="utf-8")
    dock = render[render.index("function wireComposer("):render.index("function wireDock(")]
    assert "e.isComposing || e.keyCode === 229" in dock
    assert "dockWait(i, true)" in dock and "turnWatchers.push(" in dock


# --- c. Enter that commits a composition never sends ------------------------------


@needs_node
def test_enter_while_composing_does_not_send_and_the_next_enter_does():
    got = _centre("""
    input.value = "konnichiwa";
    let prevented = 0;
    const key = extra => Object.assign({key: "Enter", shiftKey: false,
      preventDefault(){ prevented += 1; }}, extra);
    input.fire("keydown", key({isComposing: true}));
    input.fire("keydown", key({keyCode: 229}));
    await tick();
    const during = {sends: run("sends").slice(), prevented};
    input.fire("compositionend", {});
    input.fire("keydown", key({}));
    await tick();
    console.log(JSON.stringify({during, sends: run("sends")}));""")
    assert got["during"] == {"sends": [], "prevented": 0}, "the commit keystroke is left to the browser"
    assert got["sends"] == ["konnichiwa"]


# --- the dock composer, the same three ----------------------------------------------


@needs_node
def test_dock_enter_while_composing_does_not_send():
    got = _dock("""
    dmsg.value = "konnichiwa";
    let prevented = 0;
    const key = extra => Object.assign({key: "Enter", shiftKey: false,
      preventDefault(){ prevented += 1; }}, extra);
    dmsg.onkeydown(key({isComposing: true}));
    dmsg.onkeydown(key({keyCode: 229}));
    const during = {sends: run("sends").slice(), prevented};
    dmsg.onkeydown(key({}));
    console.log(JSON.stringify({during, sends: run("sends")}));""")
    assert got["during"] == {"sends": [], "prevented": 0}
    assert got["sends"] == ["konnichiwa"]


@needs_node
def test_dock_enter_during_a_running_turn_waits_and_sends_when_it_ends():
    got = _dock(f"""
    dmsg.value = {json.dumps(DRAFT)};
    run("chatRunning = true");
    dmsg.onkeydown({{key: "Enter", shiftKey: false, preventDefault(){{}}}});
    await tick();
    const during = {{sends: run("sends").slice(), kept: dmsg.value, title: dmsg.title}};
    run("chatRunning = false");
    run("tellWatchers")({{kind: "turn_end"}});
    await tick();
    console.log(JSON.stringify({{during, sends: run("sends"), title: dmsg.title}}));""")
    assert got["during"]["sends"] == [] and got["during"]["kept"] == DRAFT
    assert "a reply is still coming" in got["during"]["title"]
    assert got["sends"] == [DRAFT]
    assert got["title"] == ""


@needs_node
def test_dock_does_not_send_an_emptied_queued_box():
    got = _dock("""
    dmsg.value = "never mind";
    run("chatRunning = true");
    dmsg.onkeydown({key: "Enter", shiftKey: false, preventDefault(){}});
    dmsg.value = "";
    dmsg.oninput();
    const cleared = dmsg.title;
    dmsg.value = "typed after";
    run("chatRunning = false");
    run("tellWatchers")({kind: "turn_end"});
    await tick();
    console.log(JSON.stringify({sends: run("sends"), title: dmsg.title, cleared}));""")
    assert got == {"sends": [], "title": "", "cleared": ""}, "an emptied box drops the queue"
