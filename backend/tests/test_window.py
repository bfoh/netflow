"""The window UNDM opens for a person stays open with the program's last message (D-136).
Only this Python is started, never ssh or a terminal."""

import sys

from undm import window


def test_the_window_says_how_the_program_ended_and_waits(monkeypatch, capsys):
    waited: list[bool] = []
    monkeypatch.setattr("builtins.input", lambda *a: waited.append(True) or "")
    code = window.main(["The SSH session", sys.executable, "-c",
                        "print('no matching host key type'); import sys; sys.exit(255)"])
    out = capsys.readouterr().out
    assert code == 255 and waited == [True]
    assert "The SSH session ended (exit code 255)" in out
    assert "The connection itself failed" in out
    assert "Press Enter to close this window." in out


def test_a_normal_end_and_a_program_that_cannot_start(monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda *a: "")
    assert window.main(["The console session", sys.executable, "-c", "pass"]) == 0
    assert "ended (exit code 0).\nPress Enter" in capsys.readouterr().out
    assert window.main(["The SSH session", "/no/such/program-undm"]) == 1
    assert "could not start" in capsys.readouterr().out
    assert window.main(["only-a-label"]) == 2
