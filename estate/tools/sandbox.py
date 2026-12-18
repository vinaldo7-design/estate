"""run_command: the Terminal tool, in a throwaway container.

The model gets a shell, and the shell gets a box with nothing in it worth
taking. Every call starts a fresh container from one image and removes it
when the command ends:

- no network (`--network none`), unless ESTATE_SANDBOX_NETWORK=1;
- one folder of the host mounted, the sandbox folder, at /work. Files the
  model writes there survive between calls, so it can build something across
  several commands. Nothing else of the host is visible;
- a read-only root filesystem, a small /tmp, no Linux capabilities, no
  privilege escalation, the nobody user, and caps on memory, CPU and
  processes;
- a time limit, after which the container is killed by name.

The tool says exactly what happened: the exit code, the output (cut in the
middle when long), a timeout, or that Docker is missing. The Docker CLI is
called through `_run`, so the evals swap in a fake and never need Docker.

Settings (all optional):
  ESTATE_SANDBOX_IMAGE    image to run (default python:3.12-slim; pin a digest
                          for a fixed environment)
  ESTATE_SANDBOX_DIR      the folder mounted at /work (default <home>/sandbox)
  ESTATE_SANDBOX_TIMEOUT  seconds per command (default 60, at most 600)
  ESTATE_SANDBOX_NETWORK  1 lets the container reach the network
  ESTATE_SANDBOX_MEMORY   memory cap (default 512m)
  ESTATE_SANDBOX_CPUS     CPU cap (default 1)

When Alfred itself runs in a container, this tool needs the Docker CLI and a
Docker socket inside it. A mounted socket can start any container on the host,
which is root on the host in all but name, so docs/roadmap.md treats that as a
decision to make on purpose, not a default.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import uuid
from pathlib import Path

from estate.config import Settings
from estate.tools.registry import Tool

DEFAULT_IMAGE = "python:3.12-slim"
DEFAULT_TIMEOUT = 60
MAX_TIMEOUT = 600
MAX_OUTPUT = 8000          # characters the model reads; the middle is cut
_run = subprocess.run      # the evals replace this


def _truthy(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in ("1", "true", "yes", "on")


def sandbox_dir(settings: Settings) -> Path:
    raw = os.getenv("ESTATE_SANDBOX_DIR", "").strip()
    return Path(raw).expanduser() if raw else Path(settings.home) / "sandbox"


def _timeout(requested: int) -> int:
    try:
        default = int(os.getenv("ESTATE_SANDBOX_TIMEOUT", str(DEFAULT_TIMEOUT)))
    except ValueError:
        default = DEFAULT_TIMEOUT
    chosen = int(requested) if requested and int(requested) > 0 else default
    return max(1, min(chosen, MAX_TIMEOUT))


def _cut(text: str) -> str:
    if len(text) <= MAX_OUTPUT:
        return text
    half = MAX_OUTPUT // 2
    return f"{text[:half]}\n… [{len(text) - MAX_OUTPUT} characters cut] …\n{text[-half:]}"


def _workdir(base: Path, cwd: str) -> Path | None:
    """`cwd` is a folder inside the sandbox folder, never outside it. The
    model sees the folder as /work, so a path that starts there is read so."""
    cwd = cwd.strip()
    if cwd == "/work" or cwd.startswith("/work/"):
        cwd = cwd[len("/work"):].lstrip("/")
    target = (base / cwd).resolve() if cwd else base.resolve()
    root = base.resolve()
    return target if target == root or root in target.parents else None


def docker_args(command: str, *, name: str, mount: Path, workdir: str, image: str,
                network: bool, memory: str, cpus: str) -> list[str]:
    """The `docker run` command for one call. Kept apart so an eval can pin
    every restriction without running Docker."""
    return [
        "docker", "run", "--rm", "--name", name,
        "--network", "bridge" if network else "none",
        "--read-only", "--tmpfs", "/tmp:rw,nosuid,size=64m",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--pids-limit", "128", "--memory", memory, "--cpus", cpus,
        "--user", "65534:65534",
        "--env", "HOME=/tmp",
        "--volume", f"{mount}:/work:rw",
        "--workdir", workdir,
        image, "sh", "-c", command,
    ]


def make_run_command_tool(settings: Settings) -> Tool:

    def run_command(command: str = "", cwd: str = "", timeout_seconds: int = 0) -> str:
        if not command.strip():
            return "run_command needs a 'command': one shell command line, run with sh -c in /work."
        docker = shutil.which("docker")
        if not docker:
            return ("Docker isn't installed or isn't on PATH, so there is no sandbox to run "
                    "commands in. Install Docker Desktop or OrbStack, then try again.")
        base = sandbox_dir(settings)
        base.mkdir(parents=True, exist_ok=True)
        target = _workdir(base, cwd)
        if target is None:
            return f"run_command: '{cwd}' is outside the sandbox folder. Use a path inside /work."
        if not target.is_dir():
            return f"run_command: the folder '{cwd}' doesn't exist in the sandbox."
        inside = "/work" + ("/" + str(target.relative_to(base.resolve())) if target != base.resolve() else "")
        timeout = _timeout(timeout_seconds)
        name = f"estate-sandbox-{uuid.uuid4().hex[:12]}"
        args = docker_args(command, name=name, mount=base.resolve(), workdir=inside,
                           image=os.getenv("ESTATE_SANDBOX_IMAGE", "").strip() or DEFAULT_IMAGE,
                           network=_truthy("ESTATE_SANDBOX_NETWORK"),
                           memory=os.getenv("ESTATE_SANDBOX_MEMORY", "").strip() or "512m",
                           cpus=os.getenv("ESTATE_SANDBOX_CPUS", "").strip() or "1")
        args[0] = docker
        try:
            proc = _run(args, capture_output=True, text=True, timeout=timeout, check=False,
                        stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            try:
                _run([docker, "kill", name], capture_output=True, text=True, timeout=20, check=False)
            except (OSError, subprocess.SubprocessError):
                pass   # --rm removes it once Docker notices; the reply below stays true
            return (f"run_command timed out after {timeout}s and the container was stopped. "
                    f"Ask for a longer timeout_seconds (at most {MAX_TIMEOUT}) or split the work.")
        except OSError as exc:
            return f"run_command could not start Docker: {exc}"
        out = (proc.stdout or "") + (("\n[stderr]\n" + proc.stderr) if proc.stderr else "")
        if proc.returncode == 125:   # Docker's own failure: no daemon, no image, bad flag
            return f"Docker could not start the sandbox (exit 125): {_cut(proc.stderr or out).strip()}"
        return f"exit {proc.returncode}\n{_cut(out).strip() or '(no output)'}"

    network = "with network access" if _truthy("ESTATE_SANDBOX_NETWORK") else "with no network"
    return Tool(
        name="run_command",
        description=("Run one shell command in a throwaway Linux container and read its output. "
                     f"The container runs {network}; its only folder is /work, which keeps "
                     "files between calls. Use it to run code, check a calculation, or inspect "
                     "files you wrote there. It cannot see the user's files."),
        input_schema={
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "One shell command line, run with sh -c"},
                "cwd": {"type": "string", "description": "A folder inside /work to run in; omit for /work"},
                "timeout_seconds": {"type": "integer",
                                    "description": f"Seconds before the container is stopped (default {DEFAULT_TIMEOUT})"},
            },
            "required": ["command"],
        },
        fn=run_command,
    )
