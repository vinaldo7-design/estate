"""Decision 0152: one speech request at a time to the voice server."""

import io
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from estate.gateway import voice


def _wav() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(b"\x00\x10" * 2400)
    return buf.getvalue()


def _clip_wav() -> bytes:
    """A reference clip with enough shape for the clip check: loudness steps
    every 0.2 s for 3 s (a flat clip now refuses every line)."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        for step in range(15):
            level = (500, 8000, 2000, 16000, 1000)[step % 5]
            w.writeframes(level.to_bytes(2, "little", signed=True) * 4800)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _no_services(monkeypatch):
    monkeypatch.setattr(voice.services, "ensure", lambda *a, **k: None)
    monkeypatch.setattr(voice.services, "touch_if_enabled", lambda *a, **k: None)


def _env(tmp_path, url: str) -> dict:
    ref = tmp_path / "ref.wav"
    ref.write_bytes(_clip_wav())
    return {"ESTATE_TTS_URL": url, "ESTATE_VOICE_REF": str(ref),
            "ESTATE_VOICE_REF_TEXT": "Good evening, sir."}


def test_two_threads_never_have_two_requests_open(tmp_path):
    count = {"open": 0, "max": 0}
    guard = threading.Lock()
    reply = _wav()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            with guard:
                count["open"] += 1
                count["max"] = max(count["max"], count["open"])
            time.sleep(0.15)
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            # Counted closed before the last bytes go, so the next request
            # cannot arrive while this one still counts as open.
            with guard:
                count["open"] -= 1
            self.wfile.write(reply)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        env = _env(tmp_path, f"http://127.0.0.1:{server.server_port}")
        got: list[bytes] = []
        threads = [threading.Thread(target=lambda: got.append(voice.cloned_speech("Hello.", env)))
                   for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
    finally:
        server.shutdown()
        server.server_close()

    assert count["max"] == 1
    assert len(got) == 3
    assert all(isinstance(b, bytes) and b.startswith(b"RIFF") for b in got)


def test_the_lock_is_released_after_a_failed_request(tmp_path):
    with pytest.raises(OSError):
        voice.cloned_speech("Hello.", _env(tmp_path, "http://127.0.0.1:9"))
    assert voice.SPEECH_LOCK.acquire(blocking=False)
    voice.SPEECH_LOCK.release()
