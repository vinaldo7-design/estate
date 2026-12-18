"""DETERMINISTIC EVAL -- run_command runs in a locked-down container.

estate/tools/sandbox.py. Docker is never called here: `_run` is swapped for a
fake that records the command line. These checks pin:

1. Every restriction is on the `docker run` line: no network, read-only root,
   no capabilities, no privilege escalation, the nobody user, caps, and only
   the sandbox folder mounted.
2. The tool says exactly what happened: exit code and output, a cut middle,
   a timeout that kills the container, Docker missing, Docker's own failure.
3. The model can name a folder inside /work and nothing outside it.
4. Registration: with ESTATE_EXPERIMENTAL=1 the tool is live, not a stub.
"""

from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest

from estate.config import Settings
from estate.ops import interchange as ic
from estate.tools import experimental, sandbox


@pytest.fixture
def box(tmp_path, monkeypatch):
    for name in ("ESTATE_SANDBOX_IMAGE", "ESTATE_SANDBOX_DIR", "ESTATE_SANDBOX_TIMEOUT",
                 "ESTATE_SANDBOX_NETWORK", "ESTATE_SANDBOX_MEMORY", "ESTATE_SANDBOX_CPUS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sandbox.shutil, "which", lambda name: "/usr/local/bin/docker")
    calls: list[list[str]] = []
    reply = SimpleNamespace(returncode=0, stdout="hello\n", stderr="")

    def fake(args, **kwargs):
        calls.append(list(args))
        if isinstance(reply, Exception) and args[1] == "run":
            raise reply
        return reply if not isinstance(reply, Exception) else SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(sandbox, "_run", fake)
    settings = SimpleNamespace(home=tmp_path / "home")
    tool = sandbox.make_run_command_tool(settings)
    state = SimpleNamespace(calls=calls, tool=tool, home=tmp_path / "home", set=None)

    def set_reply(value):
        nonlocal reply
        reply = value
    state.set = set_reply
    return state


def _flag(args: list[str], name: str) -> str:
    return args[args.index(name) + 1]


# ---------------------------------------------------------------------------
# 1. The restrictions
# ---------------------------------------------------------------------------


def test_every_restriction_is_on_the_docker_line(box):
    assert box.tool.fn(command="echo hello") == "exit 0\nhello"
    (args,) = box.calls
    assert args[:3] == ["/usr/local/bin/docker", "run", "--rm"]
    assert _flag(args, "--network") == "none"
    assert "--read-only" in args and _flag(args, "--cap-drop") == "ALL"
    assert _flag(args, "--security-opt") == "no-new-privileges"
    assert _flag(args, "--user") == "65534:65534" and _flag(args, "--pids-limit") == "128"
    assert (_flag(args, "--memory"), _flag(args, "--cpus")) == ("512m", "1")
    assert _flag(args, "--tmpfs").startswith("/tmp:")
    # exactly one host folder, the sandbox folder, at /work
    mounts = [args[i + 1] for i, a in enumerate(args) if a in ("--volume", "-v", "--mount")]
    assert mounts == [f"{(box.home / 'sandbox').resolve()}:/work:rw"]
    assert _flag(args, "--workdir") == "/work"
    assert args[-4:] == ["python:3.12-slim", "sh", "-c", "echo hello"]
    assert _flag(args, "--name").startswith("estate-sandbox-")


def test_network_image_and_caps_follow_their_settings(box, monkeypatch):
    for name, value in (("ESTATE_SANDBOX_NETWORK", "1"), ("ESTATE_SANDBOX_IMAGE", "alpine:3.20"),
                        ("ESTATE_SANDBOX_MEMORY", "1g"), ("ESTATE_SANDBOX_CPUS", "2")):
        monkeypatch.setenv(name, value)
    box.tool.fn(command="true")
    (args,) = box.calls
    assert _flag(args, "--network") == "bridge" and "alpine:3.20" in args
    assert (_flag(args, "--memory"), _flag(args, "--cpus")) == ("1g", "2")


def test_the_network_switch_changes_the_legs_the_map_draws():
    assert ic.tool_legs("run_command", {}) == []
    assert ic.tool_legs("run_command", {"ESTATE_SANDBOX_NETWORK": True}) == [
        "untrusted_content", "outbound_channel"]


# ---------------------------------------------------------------------------
# 2. What the model reads
# ---------------------------------------------------------------------------


def test_the_exit_code_and_both_streams_are_reported(box):
    box.set(SimpleNamespace(returncode=2, stdout="partial\n", stderr="No such file\n"))
    out = box.tool.fn(command="cat missing")
    assert out.startswith("exit 2\n") and "partial" in out and "[stderr]\nNo such file" in out


def test_long_output_is_cut_in_the_middle(box):
    box.set(SimpleNamespace(returncode=0, stdout="a" * 6000 + "b" * 6000, stderr=""))
    out = box.tool.fn(command="yes")
    assert "characters cut" in out and out.count("a") < 6000 and out.rstrip().endswith("b")
    assert len(out) < sandbox.MAX_OUTPUT + 200


def test_a_timeout_kills_the_container_by_name(box, monkeypatch):
    monkeypatch.setenv("ESTATE_SANDBOX_TIMEOUT", "5")
    box.set(subprocess.TimeoutExpired(cmd="docker", timeout=5))
    out = box.tool.fn(command="sleep 100")
    assert "timed out after 5s" in out
    run, kill = box.calls
    assert kill[1:] == ["kill", _flag(run, "--name")]


def test_a_requested_timeout_is_capped(box):
    assert sandbox._timeout(99999) == sandbox.MAX_TIMEOUT and sandbox._timeout(0) == sandbox.DEFAULT_TIMEOUT


def test_docker_missing_is_said_plainly(box, monkeypatch):
    monkeypatch.setattr(sandbox.shutil, "which", lambda name: None)
    assert "Docker isn't installed" in box.tool.fn(command="ls") and box.calls == []


def test_dockers_own_failure_is_not_read_as_the_commands(box):
    box.set(SimpleNamespace(returncode=125, stdout="", stderr="Cannot connect to the Docker daemon"))
    assert box.tool.fn(command="ls").startswith("Docker could not start the sandbox (exit 125)")


def test_an_empty_command_runs_nothing(box):
    assert "needs a 'command'" in box.tool.fn(command="  ") and box.calls == []


# ---------------------------------------------------------------------------
# 3. Folders
# ---------------------------------------------------------------------------


def test_a_folder_inside_work_is_allowed_and_one_outside_is_not(box):
    (box.home / "sandbox" / "proj").mkdir(parents=True)
    box.tool.fn(command="ls", cwd="proj")
    box.tool.fn(command="ls", cwd="/work/proj")
    assert [_flag(a, "--workdir") for a in box.calls] == ["/work/proj", "/work/proj"]
    for bad in ("../", "/etc", "proj/../../x", "/work/../.."):
        assert "outside the sandbox" in box.tool.fn(command="ls", cwd=bad), bad
    assert "doesn't exist" in box.tool.fn(command="ls", cwd="nope")
    assert len(box.calls) == 2


def test_the_sandbox_folder_can_be_moved(box, monkeypatch, tmp_path):
    monkeypatch.setenv("ESTATE_SANDBOX_DIR", str(tmp_path / "elsewhere"))
    box.tool.fn(command="ls")
    assert f"{(tmp_path / 'elsewhere').resolve()}:/work:rw" in box.calls[0]


# ---------------------------------------------------------------------------
# 4. Registration
# ---------------------------------------------------------------------------


def test_run_command_is_live_and_no_longer_a_stub(tmp_path):
    tools = {t.name: t for t in experimental.make_tools(Settings(home=tmp_path))}
    assert [t.name for t in experimental.make_tools(Settings(home=tmp_path))][:1] == ["run_command"]
    assert not tools["run_command"].description.startswith("[coming soon]")
    assert "run_command" not in ic.STUBS and "run_command" not in [p["name"] for p in experimental.PLANNED]
