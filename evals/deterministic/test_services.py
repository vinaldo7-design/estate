"""On-demand helper services (estate/services.py, decision 0034): started when
Alfred needs one, stopped once idle. Offline: commands and health checks are
stand-ins, so nothing is started and no network is used."""

import pytest

from estate import services
from estate.services import Service, ensure, load, reap, touch

VOICE = Service("voice", "http://127.0.0.1:8880/docs", "start-voice", "stop-voice",
                "http://127.0.0.1:8880/v1/models?model_name=m", 30)


class Fake:
    """A service that is up or down, and the commands run against it."""

    def __init__(self, up):
        self.up, self.ran, self.warmed = up, [], []

    def runner(self, command, log=None):
        self.ran.append(command)
        if command.startswith("start"):
            self.up = True
        if command.startswith("stop"):
            self.up = False
        return 0

    def probe(self, url):
        return self.up

    def warmer(self, url):
        self.warmed.append(url)


def _reap_kw(fake, home):
    return {"services": {"voice": VOICE}, "home": home, "runner": fake.runner,
            "probe": fake.probe}


def _ensure(fake, tmp_path, **kw):
    return ensure("voice", services={"voice": VOICE}, home=tmp_path, runner=fake.runner,
                  probe=fake.probe, warmer=fake.warmer, sleep=lambda s: None, **kw)


def test_the_shipped_list_loads_with_voice_and_crawl4ai():
    got = load()
    assert {"voice", "crawl4ai"} <= set(got)
    assert all(s.idle_minutes == 30 for s in got.values())


def test_a_service_off_this_mac_is_refused(tmp_path):
    f = tmp_path / "s.toml"
    f.write_text('[x]\nurl = "http://example.com/health"\nstart = "a"\nstop = "b"\n')
    with pytest.raises(ValueError, match="on this Mac"):
        load(f)


def test_off_by_default_nothing_is_started_or_stopped(monkeypatch):
    monkeypatch.delenv("ESTATE_ON_DEMAND", raising=False)
    assert ensure("voice") is True
    assert reap() == []
    assert services.start_reaper() is False


def test_a_service_that_is_up_is_left_alone(tmp_path):
    fake = Fake(up=True)
    assert _ensure(fake, tmp_path) is True
    assert fake.ran == [] and fake.warmed == []


def test_a_stopped_service_is_started_and_its_model_warmed(tmp_path):
    fake = Fake(up=False)
    assert _ensure(fake, tmp_path) is True
    assert fake.ran == ["start-voice"]
    assert fake.warmed == [VOICE.warm]


def test_a_service_that_never_answers_gives_up(tmp_path):
    fake = Fake(up=False)
    fake.runner = lambda command, log=None: 0      # starts nothing
    assert _ensure(fake, tmp_path, timeout=2) is False


def test_only_a_service_idle_past_its_minutes_is_stopped(tmp_path):
    fake = Fake(up=True)
    touch("voice", tmp_path, now=1000)
    kw = _reap_kw(fake, tmp_path)
    assert reap(now=1000 + 29 * 60, **kw) == []
    assert reap(now=1000 + 31 * 60, **kw) == ["voice"]
    assert fake.ran == ["stop-voice"]


def test_use_restarts_the_idle_clock(tmp_path):
    fake = Fake(up=True)
    touch("voice", tmp_path, now=1000)
    touch("voice", tmp_path, now=1000 + 20 * 60)
    kw = _reap_kw(fake, tmp_path)
    assert reap(now=1000 + 31 * 60, **kw) == []


def test_a_service_started_by_hand_gets_the_same_wait(tmp_path):
    fake = Fake(up=True)
    kw = _reap_kw(fake, tmp_path)
    assert reap(now=5000, **kw) == []                  # first seen: the clock starts
    assert reap(now=5000 + 31 * 60, **kw) == ["voice"]


def test_a_service_already_down_is_not_stopped_again(tmp_path):
    fake = Fake(up=False)
    touch("voice", tmp_path, now=0)
    assert reap(services={"voice": VOICE}, home=tmp_path, now=10**6,
                runner=fake.runner, probe=fake.probe) == []
    assert fake.ran == []


def test_a_repo_script_runs_from_the_repo():
    argv = services._argv("scripts/voice_server.sh start")
    assert argv[0] == str(services.REPO / "scripts/voice_server.sh") and argv[1] == "start"
    assert services._argv("docker stop x") == ["docker", "stop", "x"]
