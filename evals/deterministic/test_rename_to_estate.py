"""DETERMINISTIC EVAL: the house is Estate, the butler is still Alfred (docs/PORT_LOG.md).

On 2026-12-11 the system was renamed from alfred to estate, because four
agents live in it. The word "alfred" meant two things in this repo: the
package and the butler's id. These cases pin which one moved.

    the package, the command, the settings prefix, the service label   estate
    the agent id, his own command, his wake word                       alfred
    the data folder                                                     ~/.estate, and ~/.alfred until it is moved
    the Oracle's name                                                   Donna (her id is still "oracle")
"""
from __future__ import annotations

import importlib.util
import re
import sys
import tomllib
from pathlib import Path

from estate.config import resolve_home
from estate.runtime import agents

ROOT = Path(__file__).resolve().parents[2]

_spec = importlib.util.spec_from_file_location("supervisor_for_rename", ROOT / "scripts" / "supervisor.py")
supervisor = importlib.util.module_from_spec(_spec)
sys.modules["supervisor_for_rename"] = supervisor
_spec.loader.exec_module(supervisor)

# The butler's own settings, and two Python constants that are not settings.
ALFREDS_OWN = {"ALFRED_WAKE_WORD", "ALFRED_WAKE_ACK", "ALFRED_WAKE_LANG"}
NOT_SETTINGS = {"ALFRED_KEYWORDS", "ALFRED_STORES"}


def _home(tmp_path: Path, *, new_db: bool, old_db: bool) -> Path:
    user = tmp_path / "user"
    for name, has_db in ((".estate", new_db), (".alfred", old_db)):
        if has_db:
            (user / name).mkdir(parents=True)
            (user / name / "state.db").write_text("memory")
    user.mkdir(parents=True, exist_ok=True)
    return user


# ---- the butler keeps his name ----------------------------------------------------------------

def test_the_agent_id_is_still_alfred():
    assert agents.ALFRED == "alfred" and agents.DISPLAY[agents.ALFRED] == "Alfred"
    assert agents.address("what is on today?") == ("alfred", "what is on today?")


def test_the_oracle_answers_to_donna_and_her_id_did_not_move():
    assert agents.ORACLE == "oracle" and agents.DISPLAY[agents.ORACLE] == "Donna"
    assert agents.address("Donna, look into ferries") == ("oracle", "look into ferries")
    assert agents.address("Selina, look into ferries")[0] == "alfred"   # the old name is an ordinary word now


# ---- the package and the commands -------------------------------------------------------------

def test_the_package_is_estate_and_both_commands_start_it():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["name"] == "estate"
    assert project["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"] == ["estate"]
    scripts = project["project"]["scripts"]
    assert scripts["estate"] == scripts["alfred"] == "estate.__main__:main"
    assert (ROOT / "estate" / "__main__.py").is_file() and not (ROOT / "alfred").exists()


# ---- settings: ESTATE_ for the house, ALFRED_ only for the butler's wake word ------------------

def test_no_code_reads_a_house_setting_under_the_old_prefix():
    found: dict[str, str] = {}
    for folder in ("estate", "scripts"):
        for path in sorted((ROOT / folder).rglob("*")):
            if path.suffix not in (".py", ".sh", ".toml", ".js", ".html", ".plist") or path.name == "rename_to_estate.py":
                continue
            for name in re.findall(r"\bALFRED_[A-Z0-9_]+", path.read_text(encoding="utf-8")):
                found.setdefault(name, str(path.relative_to(ROOT)))
    assert set(found) <= ALFREDS_OWN | NOT_SETTINGS, {k: v for k, v in found.items()
                                                      if k not in ALFREDS_OWN | NOT_SETTINGS}


def test_the_old_home_setting_is_not_read(tmp_path):
    user = _home(tmp_path, new_db=False, old_db=False)
    choice = resolve_home(env={"ALFRED_HOME": str(tmp_path / "elsewhere")}, cwd=tmp_path, user_home=user)
    assert choice.path == user / ".estate" and choice.rule == "global"
    choice = resolve_home(env={"ESTATE_HOME": str(tmp_path / "elsewhere")}, cwd=tmp_path, user_home=user)
    assert choice.path == tmp_path / "elsewhere" and choice.rule == "ESTATE_HOME"


# ---- the data folder: never switched to an empty one -------------------------------------------

def test_memory_under_the_old_folder_name_keeps_answering_until_it_is_moved(tmp_path):
    user = _home(tmp_path, new_db=False, old_db=True)
    choice = resolve_home(env={}, cwd=tmp_path, user_home=user)
    assert choice.path == user / ".alfred" and choice.rule == "old name"


def test_once_the_new_folder_holds_memory_it_wins(tmp_path):
    user = _home(tmp_path, new_db=True, old_db=True)
    assert resolve_home(env={}, cwd=tmp_path, user_home=user).path == user / ".estate"


def test_a_fresh_install_gets_the_new_folder(tmp_path):
    user = _home(tmp_path, new_db=False, old_db=False)
    assert resolve_home(env={}, cwd=tmp_path, user_home=user).path == user / ".estate"


def test_the_supervisor_picks_the_same_folder_as_the_app(tmp_path):
    for i, (new_db, old_db) in enumerate(((False, True), (True, True), (False, False), (True, False))):
        user = _home(tmp_path / str(i), new_db=new_db, old_db=old_db)
        assert supervisor.default_home(user) == resolve_home(env={}, cwd=tmp_path, user_home=user).path


def test_the_install_script_picks_the_same_folder_too():
    script = (ROOT / "scripts" / "install_supervisor.sh").read_text(encoding="utf-8")
    assert '[ ! -f "$HOME/.estate/state.db" ] && [ -f "$HOME/.alfred/state.db" ]' in script
    assert 'HOME_DIR="${ESTATE_HOME:-$DEFAULT_HOME}"' in script


# ---- the background service --------------------------------------------------------------------

def test_the_supervisor_starts_the_renamed_package_under_the_new_label():
    source = (ROOT / "scripts" / "supervisor.py").read_text(encoding="utf-8")
    assert '[args.python, "-m", "estate", "dashboard"]' in source
    assert 'env={"ESTATE_HOME": str(home)}' in source
    plist = ROOT / "scripts" / "launchd" / "com.estate.supervisor.plist"
    assert "<string>com.estate.supervisor</string>" in plist.read_text(encoding="utf-8")
    assert 'LABEL="com.estate.supervisor"' in (ROOT / "scripts" / "install_supervisor.sh").read_text(encoding="utf-8")
