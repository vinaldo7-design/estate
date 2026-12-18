"""DETERMINISTIC EVAL: every pytest run in this repo leaves Phoenix's plugin out.

arize-phoenix-client registers a pytest plugin that imports Phoenix's server
when pytest starts: 2.4 s of a 2.8 s one-test run on 2026-12-11. Every
`make eval`, every `make eval-changed`, every slice test of Fox's workers and
every check of the Done gate paid it. No eval uses the plugin, so pytest.ini
switches it off for all of them.
"""
from __future__ import annotations

import configparser
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def test_pytest_ini_switches_the_phoenix_plugin_off():
    ini = configparser.ConfigParser()
    ini.read(REPO / "pytest.ini")
    assert "-p no:phoenix" in ini["pytest"]["addopts"]


def test_no_other_file_holds_pytest_settings():
    # pytest reads the first of these it finds and ignores the rest, so a
    # second home for settings would silently drop the switch above.
    assert not (REPO / "tox.ini").exists() and not (REPO / "setup.cfg").exists()
    assert "[tool.pytest" not in (REPO / "pyproject.toml").read_text(encoding="utf-8")


def test_the_running_session_does_not_have_the_plugin(pytestconfig):
    assert not pytestconfig.pluginmanager.has_plugin("phoenix")
