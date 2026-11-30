"""Run a program in this console window and keep the window open when it ends (D-136).

UNDM opens SSH and console sessions for a person in a new console window on this PC
(D-098, D-118). Started directly, a program that ends at once (no answer, a refused key
exchange) closes its window with its last message, so the reason is never seen. Started
through this module, the window stays until the person presses Enter.

    python -m undm.window "SSH session" ssh.exe -p 22 user@address

The program and its arguments are passed as a list (no shell); UNDM builds them from checked
values and never puts a password in them.
"""

from __future__ import annotations

import contextlib
import subprocess
import sys

CONNECTION_FAILED = 255  # OpenSSH's exit code when the connection itself failed


def ended_message(what: str, code: int) -> str:
    """What the window says when the program has ended."""
    why = (" The connection itself failed: the lines above say why." if code == CONNECTION_FAILED
           else " The lines above say why." if code else "")
    return f"\n{what} ended (exit code {code}).{why}\nPress Enter to close this window."


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("usage: python -m undm.window <what> <program> [arguments...]")
        return 2
    what, program = argv[0], argv[1:]
    try:
        code = subprocess.call(program)  # noqa: S603 - a list built by UNDM, no shell
    except OSError as e:
        print(f"{what} could not start: {e}")
        code = 1
    except KeyboardInterrupt:
        code = 130
    print(ended_message(what, code))
    with contextlib.suppress(EOFError, KeyboardInterrupt):
        input()
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
