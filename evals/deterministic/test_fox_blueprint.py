"""Fox's page is a blueprint (decision 0077). On the phone it is the one
skeleton in his palette, with the radar of his job board as its core
(decision 0083). Offline file checks."""
from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static"


def test_the_fox_face_repaints_the_same_page_blue():
    css = (STATIC / "phone" / "phone.css").read_text()
    face = re.search(r'body\[data-agent="fox"\]\{([^}]*)\}', css).group(1)
    assert "--ph-acc:var(--ph-f-acc)" in face and "--ph-ground:var(--ph-f-ground)" in face
    assert "var(--ph-grid-major)" in css and "var(--bad)" not in css
    # the dashboard's Fox page keeps its own blueprint tokens
    tokens = (STATIC / "design" / "tokens.css").read_text()
    for name in ("--fox-paper", "--fox-blue", "--fox-grid", "--fox-grid-major", "--fox-line"):
        value = re.search(rf"{name}:([^;]*);", tokens).group(1)
        assert "var(--accent" in value, name


def test_the_fox_face_is_alfreds_skeleton_with_his_radar():
    js = (STATIC / "phone" / "phone.js").read_text()
    html = (STATIC / "phone" / "index.html").read_text()
    assert 'data-face="fox"' in html and 'if (b.dataset.face) phPick(b.dataset.face);' in js
    assert "PHV.bpos = phDrawFox(" in js and "phRadarPlace(jobs)" in js    # his core: the job board as a radar
    assert "phSend(message, PH.face)" in js                                 # the typed line goes to whoever's face it is
    assert 'phEntry(r.role, r.text, r.at, "Fox")' in js                     # his own log
    # the round-2 title block and dimension line are replaced by the shared header box
    assert "ph-titleblock" not in html and "ph-dimline" not in html and 'id="ph-tb"' in html


def test_his_page_data_carries_the_job_board(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from estate.db import connect
    from estate.ops import dashboard
    from estate.runtime import jobs

    conn = connect(tmp_path)
    jobs.create(conn, "Add  a   Builds page")
    conn.close()
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    data = dashboard.fox_data()
    assert [(j["id"], j["brief"], j["status"]) for j in data["jobs"]] == [(1, "Add a Builds page", "queued")]
