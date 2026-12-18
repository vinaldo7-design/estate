"""DETERMINISTIC EVAL: a slow line never silences the call, and a hidden
macOS permission prompt is named at once (decision 0276). Offline: no model,
no network, no audio, no osascript.

The owner's call of 2026-12-18: a reminder hung 25 s on a Reminders prompt
nobody could see, and the phone said "Voice is off" while the voice was up.
The node tests skip where node is not installed; the Python checks always run.
"""

from __future__ import annotations

import subprocess

import pytest

from estate.gateway import call
from estate.ops import phone
from estate.runtime import approvals
from estate.tools import apple
from evals.helpers import js_function as _body
from evals.helpers import run_node as _node

PHONE_JS = (phone.APP / "phone.js").read_text(encoding="utf-8")
LINE = "The Mac is showing a permission prompt for Reminders. Allow it at the Mac, or over Screen Sharing."


# --- the voice ---------------------------------------------------------------

def _hint(off: str) -> str:
    return _node(_body(PHONE_JS, "phHintNow") + f"""
const PH_WAKE = "wake", PH_HEAR = "hear", PH_VOICE_OFF = "off", PH_VOICE_SLOW = "slow";
const el = {{textContent: "", hidden: true}};
function phEl(){{ return el; }}
const PHC = {{on: true, stuck: false, unheard: false, voiceOff: "{off}"}};
phHintNow();
console.log(JSON.stringify(el.textContent));""")


def test_only_a_409_says_the_voice_is_off():
    assert _hint("off") == "off"
    assert _hint("down") == "slow"
    assert _hint("") == ""
    assert "The voice is tried again on the next one" in PHONE_JS
    assert 'PHC.voiceOff = res.status === 409 ? "off" : "down"' in _body(PHONE_JS, "phSay")


def test_a_slow_line_is_shown_and_the_next_line_is_spoken():
    got = _node(_body(PHONE_JS, "phWithin") + "\nasync " + _body(PHONE_JS, "phSay") + """
const PH_SPEAK_WAIT_MS = 30;
const PHC = {cut: 0, on: true, voiceOff: ""};
let shown = [], played = 0, asked = 0;
function phApi(){ asked++; return asked === 1 ? new Promise(() => {})
  : Promise.resolve({ok: true, arrayBuffer: async () => new ArrayBuffer(4)}); }
function phCallVoice(){ return "v"; }
function phTiming(){ return {}; }
function phShowAsText(t){ shown.push(t); }
function phHintNow(){}
async function phPlay(){ played++; return true; }
function phUnheard(){}
(async () => { await phSay("Shall I go ahead, sir?"); const mid = PHC.voiceOff;
  await phSay("Done, sir."); console.log(JSON.stringify({shown, played, asked, mid, off: PHC.voiceOff})); })();""")
    assert got == {"shown": ["Shall I go ahead, sir?"], "played": 1, "asked": 2, "mid": "down", "off": ""}


def test_a_verdict_that_runs_long_gets_a_holding_line():
    body = _body(PHONE_JS, "phHeardText")
    got = _node("async " + body + """
const PH_VERDICT_HOLD_MS = 20, PH_HOLD_LINE = "One moment, sir.";
const PH = {busy: false};
const PHC = {on: true, ask: {id: 185}, interview: null};
const said = [];
function phHeard(){}
function phApi(){ return new Promise(ok => setTimeout(() => ok({json: async () => ({verb: "approve", line: "Done, sir."})}), 80)); }
function phSpeak(t){ said.push(t); }
function phAskCard(){}
function phLoadApprovals(){}
async function phAfterTurn(){}
phHeardText("yes").then(() => console.log(JSON.stringify(said)));""")
    assert got == ["One moment, sir.", "Done, sir."]


def test_a_quick_verdict_has_no_holding_line():
    got = _node("async " + _body(PHONE_JS, "phHeardText") + """
const PH_VERDICT_HOLD_MS = 200, PH_HOLD_LINE = "One moment, sir.";
const PH = {busy: false};
const PHC = {on: true, ask: {id: 185}, interview: null};
const said = [];
function phHeard(){}
function phApi(){ return Promise.resolve({json: async () => ({verb: "approve", line: "Done, sir."})}); }
function phSpeak(t){ said.push(t); }
function phAskCard(){}
function phLoadApprovals(){}
async function phAfterTurn(){}
phHeardText("yes").then(() => setTimeout(() => console.log(JSON.stringify(said)), 300));""")
    assert got == ["Done, sir."]


# --- the permission probe ----------------------------------------------------

def _mac(monkeypatch, hang: bool):
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        if cmd[0] == "osascript" and hang:
            raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
        return subprocess.CompletedProcess(cmd, 0, stdout="3", stderr="")

    monkeypatch.setattr(apple.sys, "platform", "darwin")
    monkeypatch.setattr(apple, "ensure_running", lambda app, timeout=12.0: None)
    monkeypatch.setattr(apple.subprocess, "run", run)
    monkeypatch.setattr(apple, "_prompts", {})
    return calls


def test_a_probe_that_times_out_names_the_prompt_in_plain_words(monkeypatch):
    calls = _mac(monkeypatch, hang=True)
    assert apple.permission_probe("Reminders") == LINE
    assert calls[0][-1] == 'tell application "Reminders" to count lists'
    assert apple.known_prompt("Reminders") == LINE
    assert apple.probe_prompts(("Reminders",)) == [LINE]


def test_a_waiting_prompt_fails_the_reminder_at_once_not_after_25s(monkeypatch):
    calls = _mac(monkeypatch, hang=True)
    got = apple.create_reminder("Buy flowers from Tesco", "")
    assert got == f"Reminder failed: {LINE}"
    assert len(calls) == 1   # the probe only; the 25 s write never ran
    assert call.done_line("create_reminder", got) == f"That didn't go through, sir. {LINE}"


def test_the_probe_runs_once_a_day_when_the_mac_answers(monkeypatch):
    calls = _mac(monkeypatch, hang=False)
    assert apple.create_reminder("A", "") == "Reminder created: A"
    assert apple.create_reminder("B", "") == "Reminder created: B"
    assert [c[-1] for c in calls].count('tell application "Reminders" to count lists') == 1
    assert apple.known_prompt("Reminders") == ""


def test_a_known_prompt_is_on_the_card_and_said_on_the_call_at_once(monkeypatch):
    _mac(monkeypatch, hang=True)
    apple.permission_probe("Reminders")
    text = approvals.summary("create_reminder", {"title": "Buy flowers", "due": "tomorrow 10:00"})
    assert text.startswith(LINE) and "Buy flowers" in text
    assert call.ask_line({"tool": "create_reminder"}, fresh=True) == f"{LINE} Shall I go ahead, sir?"
    monkeypatch.setattr(apple, "_prompts", {})
    assert call.ask_line({"tool": "create_reminder"}, fresh=True) == "Shall I go ahead, sir?"


def test_a_failed_write_is_never_reported_as_done():
    assert call.done_line("create_note", "Note failed: -1743 not allowed") == \
        "That didn't go through, sir. The reason is on the Approvals page."
    assert call.done_line("create_reminder", "Reminder created: A") == "Done, sir."


def test_a_prompt_found_yesterday_is_not_said_today(monkeypatch):
    monkeypatch.setattr(apple, "_prompts", {"Reminders": ("2000-01-01", LINE)})
    assert apple.known_prompt("Reminders") == ""


def test_the_probe_never_runs_osascript_off_a_mac(monkeypatch):
    monkeypatch.setattr(apple.sys, "platform", "linux")
    monkeypatch.setattr(apple.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("ran")))
    monkeypatch.setattr(apple, "_prompts", {})
    assert apple.permission_probe("Reminders") == ""


class _Stop(Exception):
    pass


def _passes(n):
    left = [n]

    def sleep(_):
        left[0] -= 1
        if not left[0]:
            raise _Stop
    return sleep


def test_the_dashboard_probes_at_start_so_the_first_ask_already_knows(monkeypatch):
    from pathlib import Path

    from estate.ops import dashboard

    src = Path(dashboard.__file__).read_text(encoding="utf-8")
    main = src[src.index("def main("):]
    assert "if load_settings().apple_tools:" in main and "target=_apple_prompt_probe" in main
    _mac(monkeypatch, hang=True)
    watch = apple.watch_prompts
    monkeypatch.setattr(apple, "watch_prompts", lambda: watch(sleep=_passes(1)))
    with pytest.raises(_Stop):
        dashboard._apple_prompt_probe()
    # before any write was approved, the call's first ask names the prompt
    assert call.ask_line({"tool": "create_reminder"}, fresh=True) == f"{LINE} Shall I go ahead, sir?"
    # and the dashboard's top bar shows it
    monkeypatch.setattr("estate.ops.housekeeping.agents_state", lambda home, **kw: {"agents": []})
    assert LINE in dashboard.estate_data()["notices"]


def test_a_running_dashboard_probes_again_when_the_day_changes(monkeypatch):
    calls = _mac(monkeypatch, hang=False)
    days = iter(["2026-12-18"] * 3 + ["2026-12-19"] * 8)
    monkeypatch.setattr(apple, "_today", lambda: next(days))
    with pytest.raises(_Stop):
        apple.watch_prompts(sleep=_passes(3), apps=("Reminders",))
    probes = [c for c in calls if c[-1] == 'tell application "Reminders" to count lists']
    assert len(probes) == 2   # the first day once, the new day once, not every pass


def test_an_allowed_prompt_clears_on_the_next_pass(monkeypatch):
    _mac(monkeypatch, hang=False)
    monkeypatch.setattr(apple, "_prompts", {"Reminders": (apple._today(), LINE)})
    with pytest.raises(_Stop):
        apple.watch_prompts(sleep=_passes(1), apps=("Reminders",))
    assert apple.known_prompts(("Reminders",)) == []


def test_the_launch_and_probe_count_against_the_25s_budget(monkeypatch):
    timeouts = []
    _mac(monkeypatch, hang=False)
    monkeypatch.setattr(apple.subprocess, "run", lambda cmd, **kw: (
        timeouts.append(kw.get("timeout")), subprocess.CompletedProcess(cmd, 0, "", ""))[1])
    clock = iter([0.0, 12.0, 12.0, 12.0, 12.0])   # the probe's launch and read took 12 s
    monkeypatch.setattr(apple.time, "monotonic", lambda: next(clock))
    apple._write("Reminders", 'tell application "Reminders" to count lists')
    assert timeouts == [15, 13]   # the write gets what the probe left of 25 s


def test_a_cold_launch_after_a_clean_probe_counts_against_the_25s_budget(monkeypatch):
    timeouts, now = [], [0.0]
    _mac(monkeypatch, hang=False)
    monkeypatch.setattr(apple, "_prompts", {"Reminders": (apple._today(), "")})   # probed clean today
    monkeypatch.setattr(apple, "ensure_running", lambda app, timeout=12.0: now.__setitem__(0, now[0] + 20.0))
    monkeypatch.setattr(apple.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(apple.subprocess, "run", lambda cmd, **kw: (
        timeouts.append(kw.get("timeout")), subprocess.CompletedProcess(cmd, 0, "", ""))[1])
    apple._write("Reminders", 'tell application "Reminders" to count lists')
    assert timeouts == [5]   # the app took 20 s to open; the write gets the 5 s left


def test_the_top_bar_draws_a_notice():
    import re
    from pathlib import Path

    js = Path(apple.__file__).parents[1].joinpath("ops/static/views/estate.js").read_text(encoding="utf-8")
    assert re.search(r"data\.notices", js) and 'class="est-notice"' in js
