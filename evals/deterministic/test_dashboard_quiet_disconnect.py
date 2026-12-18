"""A client that hangs up mid-reply does not print a traceback.

The dashboard's error log held full stdlib tracebacks for BrokenPipeError and
ConnectionResetError, which only mean a browser closed a tab or dropped a poll.
Other errors still print.
"""

from __future__ import annotations

from estate.ops.dashboard import Server


def _printed(error: BaseException, capsys) -> str:
    server = Server.__new__(Server)
    try:
        raise error
    except BaseException:
        server.handle_error(None, ("127.0.0.1", 1))
    return capsys.readouterr().err


def test_broken_pipe_is_quiet(capsys):
    assert _printed(BrokenPipeError(), capsys) == ""


def test_connection_reset_is_quiet(capsys):
    assert _printed(ConnectionResetError(), capsys) == ""


def test_other_errors_still_print(capsys):
    assert "ValueError" in _printed(ValueError("boom"), capsys)
