import os
import sys
import tempfile
import time
from pathlib import Path

import pytest

# evals/ sits next to estate/, not inside it — make both importable when
# running `pytest evals` from the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# The environment as the person's shell set it, kept for the scoreboard below:
# it is the one thing here that writes to the real home.
_SHELL_ENV = dict(os.environ)
_STARTED = time.monotonic()


# Every test gets a throwaway home. Without this, a test that builds Settings()
# resolves to the repo's ./.estate (a maintainer's real memory) or to the
# person's real ~/.estate. Set before estate.config is imported, so a .env that
# names ESTATE_HOME cannot override it. Tests of the resolution rules pass their
# own env, cwd and user_home.
#
# Every other ESTATE_* variable, and Alfred's own ALFRED_WAKE_* three, is dropped first. A run started from inside
# Alfred (a /workshop turn's `make eval`) inherits the running dashboard's
# settings, such as ESTATE_PROVIDER=claude-plan, and the tests would then take
# that route instead of the one they script (2026-12-08: 119 failures on
# claude_agent_sdk). Tests that need a setting set it themselves.
for _name in [n for n in os.environ if n.startswith(("ESTATE_", "ALFRED_"))]:
    del os.environ[_name]
os.environ["ESTATE_HOME"] = tempfile.mkdtemp(prefix="alfred-evals-")

# Every test gets the default provider. Without this, a shell that exports
# ESTATE_PROVIDER decides which route every Settings() takes: under
# ESTATE_PROVIDER=claude-plan (the shell a workshop turn runs in) each test that
# builds an Alfred imported claude_agent_sdk, and about 130 failed on a machine
# without the `plan` extra. Set before estate.config is imported, so a .env
# cannot override it either. A test of another provider passes it to Settings
# or uses monkeypatch.setenv.
os.environ["ESTATE_PROVIDER"] = "anthropic"

# Decision 0021: consolidation's default trigger is importance, which leaves
# a scripted batch of "hi" unconsolidated. The suite's consolidation tests
# script N exchanges and pin what one batch does, so they run on the every-N
# rule; test_consolidation_trigger.py drops this to test the default.
os.environ["ESTATE_CONSOLIDATE_TRIGGER"] = "count"


# Decision 0059: no test may open the owner's real Messages history or address
# book. The iMessage reader's paths point at a folder that holds neither, for
# the whole session (session fixtures included); a test that needs a chat.db
# builds one and monkeypatches imessage.DB to it.
from estate.tools import imessage as _imessage  # noqa: E402

_NO_MESSAGES = Path(tempfile.mkdtemp(prefix="alfred-evals-no-messages-"))
_imessage.DB = _NO_MESSAGES / "chat.db"
_imessage.CONTACTS = _NO_MESSAGES / "AddressBook"
# Decision 0060: the same for WhatsApp Desktop's ChatStorage.sqlite.
from estate.tools import whatsapp as _whatsapp  # noqa: E402

_whatsapp.DB = _NO_MESSAGES / "ChatStorage.sqlite"


def _real_home() -> Path:
    """The home Alfred would use outside the tests: the shell's ESTATE_HOME,
    then the nearest .env's, then the rules in estate.config.resolve_home."""
    from dotenv import dotenv_values, find_dotenv

    from estate.config import resolve_home

    env = dict(_SHELL_ENV)
    if not env.get("ESTATE_HOME") and (dotenv := find_dotenv(usecwd=True)):
        env["ESTATE_HOME"] = dotenv_values(dotenv).get("ESTATE_HOME") or ""
    return resolve_home(env=env).path


@pytest.fixture(autouse=True)
def _fresh_gateway_door():
    """The front door's rate windows, repeats and queue live in the process
    (estate/gateway/door.py). Each test starts with them empty, so one test's
    "hello" is not another's repeat (decision 0017)."""
    from estate.gateway import door

    door.reset()
    yield
    door.reset()


@pytest.fixture(autouse=True)
def _no_real_studio(request, monkeypatch):
    """Decision 0159: no test reads the real Mac or asks a model server on it.
    test_macstats.py fakes the layer below, so it keeps the real functions."""
    if request.node.path.name == "test_macstats.py":
        return
    from estate.ops import macstats

    monkeypatch.setattr(macstats, "_output", lambda args: None)
    monkeypatch.setattr(macstats, "_listed", lambda url, key, name: [])


@pytest.fixture(autouse=True)
def _no_build_note_writer(request, monkeypatch):
    """Decision 0232: no test starts a background model call for a build
    paragraph. test_build_notes.py runs the writer itself, with a fake model."""
    if request.node.path.name == "test_build_notes.py":
        return
    from estate.runtime import build_notes

    monkeypatch.setattr(build_notes, "SPAWN", lambda fn, *args: None)


def pytest_addoption(parser):
    parser.addoption("--capability", action="store_true", default=False,
                     help="run only the capability tests, the ones expected to fail today "
                          "(make eval-capability, decision 0012)")


def pytest_configure(config):
    config.addinivalue_line("markers", "capability: expected to fail today; left out of make eval "
                                       "and CI, run by make eval-capability (decision 0012)")


def pytest_collection_modifyitems(config, items):
    """Regression or capability: each run is one suite, never both. A run
    given its own marker expression (`-m capability`) chooses for itself.
    The option has a default because a bare `pytest` from the repo root loads
    this conftest too late to register it."""
    from evals import scoreboard

    if getattr(config.option, "markexpr", ""):
        return
    kept, dropped = scoreboard.split_suite(items, config.getoption("capability", default=False))
    if dropped:
        config.hook.pytest_deselected(items=dropped)
        items[:] = kept


def pytest_sessionfinish(session, exitstatus):
    """Put a whole `make eval` or `make eval-capability` run on Alfred's
    scoreboard (evals/scoreboard.py). A scoreboard that cannot be written
    never fails the run."""
    try:
        from evals import scoreboard

        config = session.config
        option = config.option
        capability = config.getoption("capability", default=False)
        reporter = config.pluginmanager.get_plugin("terminalreporter")
        if capability and reporter is not None:
            print("\n" + scoreboard.pass_rate({k: reporter.stats.get(k, []) for k in ("passed", "failed", "error")}))
        if reporter is None or not scoreboard.is_whole_suite(
                list(config.args), Path(config.invocation_params.dir),
                keyword=getattr(option, "keyword", ""), markexpr=getattr(option, "markexpr", ""),
                collect_only=getattr(option, "collectonly", False),
                last_failed=getattr(option, "lf", False), max_fail=getattr(option, "maxfail", 0)):
            return
        stats = {kind: [report.nodeid for report in reporter.stats.get(kind, [])]
                 for kind in ("passed", "failed", "error", "skipped")}
        row = scoreboard.record(_real_home(), stats, time.monotonic() - _STARTED,
                                suite="capability" if capability else "regression")
        print(f"\nscoreboard: recorded as run {row} in {_real_home() / 'self' / 'self.db'}")
    except Exception as exc:
        print(f"\nscoreboard: this run was not recorded ({exc})")
