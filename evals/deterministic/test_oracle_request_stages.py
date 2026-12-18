"""DETERMINISTIC EVAL -- each stage of a research request is timed (decision 0218).

A request opens a stage row when it is made; every status change closes the
open row and opens the next, in the same write as the status. So Donna's page
can show the time spent queued, running and filed.
"""

from __future__ import annotations

from estate.runtime.oracle import requests

QUESTION = "What changed in the latest SQLite release?"


def test_a_request_moves_through_queued_running_and_filed(tmp_path):
    req = requests.ask(tmp_path, QUESTION, "alfred")
    requests.start(tmp_path, req["id"])
    requests.file_result(tmp_path, req["id"], "The report.")
    stages = requests.stages(tmp_path, req["id"])
    assert [s["stage"] for s in stages] == ["queued", "running", "filed"]
    assert stages[0]["ended_at"] == stages[1]["started_at"]
    assert stages[1]["ended_at"] == stages[2]["started_at"]
    assert stages[2]["ended_at"] is None   # filed is where it rests


def test_a_change_to_another_field_opens_no_stage(tmp_path):
    req = requests.ask(tmp_path, QUESTION, "alfred")
    requests.start(tmp_path, req["id"])
    requests._set(tmp_path, req["id"], status="running", tokens=5)
    assert [s["stage"] for s in requests.stages(tmp_path, req["id"])] == ["queued", "running"]


def test_a_standing_request_is_filed_then_queued_again(tmp_path):
    req = requests.ask(tmp_path, QUESTION, "alfred", kind_="standing")
    requests.start(tmp_path, req["id"])
    done = requests.file_result(tmp_path, req["id"], "The report.")
    assert done["status"] == "queued"
    assert [s["stage"] for s in requests.stages(tmp_path, req["id"])] == \
        ["queued", "running", "filed", "queued"]


def test_stages_are_kept_per_request(tmp_path):
    one = requests.ask(tmp_path, QUESTION, "alfred")
    two = requests.ask(tmp_path, QUESTION, "fox")
    requests.start(tmp_path, one["id"])
    assert [s["stage"] for s in requests.stages(tmp_path, two["id"])] == ["queued"]
