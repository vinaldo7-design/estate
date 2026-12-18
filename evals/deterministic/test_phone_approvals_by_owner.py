"""Each phone face shows only its own agent's approvals (decision 0269).

The owner, 15 Dec, on Donna's page: Fox's ship card and "7 approvals" that
were Alfred's. phOwner decides whose a request is once; the card, the counts,
the header and the Files sheet all read phPendingFor.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from evals.deterministic.test_indepth_wing_works import NODE, needs_node

PHONE = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static" / "phone"
JS = (PHONE / "phone.js").read_text(encoding="utf-8")
CSS = (PHONE / "phone.css").read_text(encoding="utf-8")

ROWS = [
    {"id": 1, "tool": "merge_pr", "status": "pending", "args": {"pr": 221}, "gordon": {"verdict": "pass"}},
    {"id": 2, "tool": "send_imessage", "status": "pending", "args": {"agent": "oracle", "body": "hi"}},
    {"id": 3, "tool": "save_note", "status": "pending", "args": {"text": "x"}},
    {"id": 4, "tool": "send_imessage", "status": "pending", "args": {"agent": "fox", "body": "built"}},
    {"id": 5, "tool": "send_imessage", "status": "pending", "args": {"body": "unsigned"}},
    {"id": 6, "tool": "send_imessage", "status": "pending", "args": {"agent": "alfred", "body": "mine"}},
    {"id": 7, "tool": "save_note", "status": "approved", "args": {"text": "done"}},
]
WANT = {
    "donna": [2],
    "alfred": [3, 5, 6],
    "fox": [1, 4],
    "gordon": [],
    "estate": [1, 2, 3, 4, 5, 6],
}


def _run() -> dict:
    piece = JS.split("const PH_SHELF", 1)[1].split("function phShelve(id){", 1)[0]
    script = (
        "const localStorage = {getItem: () => null};\n"
        f"const PH = {{face: 'estate', approvals: {{requests: {json.dumps(ROWS)}, pending: 6}}}};\n"
        "const PH_SHELF" + piece + "\n"
        "const out = {};\n"
        "for (const f of ['donna', 'alfred', 'fox', 'gordon', 'estate']) {\n"
        "  PH.face = f;\n"
        "  out[f] = {cards: phPending().map(r => r.id), count: phCountFor(f)};\n"
        "}\n"
        "console.log(JSON.stringify(out));\n"
    )
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=20, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@needs_node
def test_each_face_shows_only_its_own_agents_requests():
    got = _run()
    for face, ids in WANT.items():
        assert got[face]["cards"] == ids, face


@needs_node
def test_foxs_merge_card_is_on_no_other_face_and_donnas_text_is_not_alfreds():
    got = _run()
    for face in ("donna", "alfred", "gordon"):
        assert 1 not in got[face]["cards"], face
    assert 2 not in got["alfred"]["cards"]


@needs_node
def test_each_faces_count_equals_its_own_cards():
    got = _run()
    for face, row in got.items():
        assert row["count"] == len(row["cards"]), face


def _body(name: str) -> str:
    return JS.split(f"function {name}(", 1)[1].split("\n}\n", 1)[0]


def test_every_count_and_list_goes_through_the_one_owner_function():
    assert "phOwner(r) === face" in _body("phPendingFor")
    assert "phCountFor(PH.face)" in _body("phHeaderData")
    assert "phPending()" in _body("phFiles") and "phOwner(r) === PH.face" in _body("phFiles")
    assert 'phPendingFor("fox")' in _body("phMergeId")
    assert "phCounts()" in _body("phWaiting") and "phCounts()" in _body("phFace")
    assert "PH.approvals.pending" not in _body("phLoadApprovals")
    assert "waiting across everyone" in JS


def test_the_verdict_row_sticks_inside_the_cards_scroll_box():
    assert 'class="ph-row ph-verdict"' in _body("phWriteCard")
    assert "#ph-card .ph-verdict{position:sticky;" in CSS
