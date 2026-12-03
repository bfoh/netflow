"""Generic SSH/CLI driver built on Netmiko.

EXPERIMENTAL. Written from public documentation of each platform's CLI and of
Netmiko, and tested only against fake connections. Nothing here has been
validated on lab equipment yet; see docs/vendor-support/support-matrix.md.

What it does:
* read-only: connect, facts (best-effort parsing; raw output kept), running
  config, backup (the running config is stored by UNDM; nothing is written to
  the device);
* impacting: apply configuration lines in *merge* mode, save.
What it does NOT do: replace mode, rollback, firmware. Those are reported as
UNSUPPORTED so the orchestrator ends in manual recovery instead of guessing.

Success is never assumed from transmission: errors printed by the device fail
the operation, and the orchestrator verifies by reading the configuration back.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import re
import socket
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, ClassVar, Literal

from undm.domain.operations import DeviceOperation
from undm.drivers.base import (
    ApplyMode,
    Capability,
    ConfigurationBackup,
    Credentials,
    DeviceDriver,
    DeviceFacts,
    OperationResult,
    TransferInfo,
)
from undm.security.redaction import redact_text

Op = DeviceOperation
C = Capability

SSH_CAPABILITIES = frozenset(
    {C.SSH, C.CONFIGURATION_BACKUP, C.CONFIGURATION_APPLY}
)

# Lines that carry no configuration or are never displayed in running config.
_ALWAYS_IGNORED = {"!", "end", "exit", "next", "no shutdown", "set status up"}
# A device's own words that it gave up fetching a file (failed, timed out, unreachable).
_GAVE_UP = re.compile(r"fail|timed?\s*out|timeout|unreachable|no response", re.IGNORECASE)
# Its words that it began fetching a file (e.g. "% Loading /x from TFTP server <this PC>",
# bench 2026-12-03, D-148).
_STARTED = re.compile(r"\b(loading|download|downloading|fetching|transferring)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Dialogue:
    """How an interactive command ended, with everything the device printed."""

    output: str
    replies: list[str]
    ended: Literal["prompt", "closed", "timeout", "stopped", "restarting"]
    detail: str = ""
    answered_at: int = 0  # length of the output when UNDM last answered a question

    @property
    def unanswered(self) -> str:
        """What the device printed after UNDM's last answer."""
        return self.output[self.answered_at:]

    @property
    def tail(self) -> str:
        """The end of the device output, safe to show (secrets redacted)."""
        return redact_text(self.output)[-1500:]



def tcp_port_open(host: str, port: int, timeout: float = 3.0) -> bool:
    """True if a TCP connection to host:port succeeds (used to notice a device that went
    down without closing its session, e.g. restarting)."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False

def _default_factory(**kwargs: Any) -> Any:
    from netmiko import ConnectHandler  # imported lazily: heavy dependency

    return ConnectHandler(**kwargs)


class LoginDialogueError(Exception):
    """The device asked something at login that UNDM does not answer, or refused an answer."""

    def __init__(self, message: str, shown: str) -> None:
        super().__init__(message)
        self.shown = shown


class SshCliDriver(DeviceDriver):
    netmiko_device_type: ClassVar[str]
    facts_commands: ClassVar[tuple[str, ...]]
    running_config_command: ClassVar[str]
    # Device output that means a configuration line was rejected.
    error_pattern: ClassVar[str] = (
        r"% ?Invalid input|% ?Incomplete command|% ?Ambiguous command|Invalid input"
        r"|Command fail|parse error|Unknown action|entry not found|not found in datasource"
    )
    # Header/comment lines in configuration files that must not be sent to the device.
    skip_line_patterns: ClassVar[tuple[str, ...]] = (r"^\s*!", r"^\s*#")
    # Model/firmware combinations on which the facts parser was checked against real output.
    parser_validated_on: ClassVar[tuple[str, ...]] = ()
    connect_timeout: ClassVar[int] = 15
    # Shown when the login worked but no command prompt followed (platform-specific advice).
    prompt_hint: ClassVar[str] = ("It may be asking for a new password or showing a banner: "
                                  "open an SSH session by hand once to see it.")
    read_timeout: ClassVar[int] = 120
    poll_interval: ClassVar[float] = 0.2  # pause between reads while a dialogue is quiet
    # Replaced in tests with a fake connection factory.
    connection_factory: ClassVar[Callable[..., Any]] = staticmethod(_default_factory)

    # Whether the driver knows the device's questions when it demands a new password at
    # login (``_login_dialogue``); only then is ``offer_password_change`` acted on.
    answers_password_change: ClassVar[bool] = False

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._conn: Any = None
        self._password_change_to: Credentials | None = None

    def offer_password_change(self, credentials: Credentials | None) -> None:
        self._password_change_to = credentials if self.answers_password_change else None

    def _login_dialogue(self, conn: Any, new: Credentials) -> bool:
        """Answer a demanded password change right after login; True if one was made."""
        return False

    @staticmethod
    def _hand_back(conn: Any, text: str) -> None:
        """Give text read during the login dialogue back to Netmiko.

        Netmiko's session preparation waits for the prompt the device printed by itself
        (for FortiOS without pressing Enter first, bench 2026-11-24), so a prompt UNDM has
        already read must be handed back or the login times out."""
        if not text:
            return
        if hasattr(conn, "_read_buffer"):
            conn._read_buffer = text + conn._read_buffer
        else:  # pragma: no cover - other Netmiko versions: ask for a fresh prompt
            conn.write_channel(conn.RETURN)

    # -- helpers ------------------------------------------------------------------
    def _need(self, op: DeviceOperation) -> OperationResult | None:
        if self._conn is None:
            return OperationResult.failed(op, "Not connected")
        return None

    def _send(self, command: str) -> str:
        return str(self._conn.send_command(command, read_timeout=self.read_timeout))

    def _prompt_pattern(self) -> str:
        base = re.escape(str(getattr(self._conn, "base_prompt", "") or ""))
        return (base + r"[^\n]*[#>]\s*$") if base else r"[#>]\s*$"

    def _dialogue(self, command: str, answers: list[tuple[str, str]], *, timeout: float,
                  idle_timeout: float = 60.0,
                  patient: Callable[[str], bool] | None = None,
                  clear: bool = True, poll: float | None = None,
                  restarting: str | None = None,
                  prompt_ok: Callable[[str], bool] | None = None) -> Dialogue:
        """Run a command that asks questions and report how the exchange ended.

        ``answers`` is an ordered list of (question regex, reply). When the output ends
        with a known question the reply is sent. The exchange ends at the prompt
        ("prompt"), when the device closes the session ("closed"), or when it goes
        quiet ("timeout"). An unknown question is never answered: the device then goes
        quiet and the caller gets its text back, after ``idle_timeout`` rather than
        after the whole ``timeout``. ``patient(output so far)`` may report that silence
        is expected (for example while the device writes a file it has received).
        ``prompt_ok(output so far)`` may report that the prompt cannot be back yet (for
        example while the device is still fetching a file); the prompt is then checked
        again with the next output or while the session is quiet.

        Never raises for device behaviour; the caller decides what each ending means.
        ``clear=False`` skips discarding unread output first (for back-to-back statements
        that each ended at the prompt); ``poll`` overrides the pause between reads.
        """
        conn = self._conn
        enter = str(getattr(conn, "RETURN", "\n"))
        prompt = re.compile(self._prompt_pattern())
        questions = [(re.compile(f"(?:{q})\\s*$"), a) for q, a in answers]
        output, replies, answered = "", [], 0
        try:
            if clear:
                conn.clear_buffer()
            conn.write_channel(command + enter)
            start = last_data = time.monotonic()
            while True:
                chunk = str(conn.read_channel() or "")
                now = time.monotonic()
                if chunk:
                    output, last_data = output + chunk, now
                    pending = output[answered:]
                    reply = next((a for q, a in questions if q.search(pending)), None)
                    if reply is not None:
                        conn.write_channel(reply + enter)
                        replies.append(reply)
                        answered = len(output)
                    elif prompt.search(pending) and (prompt_ok is None or prompt_ok(output)):
                        return Dialogue(output, replies, "prompt", answered_at=answered)
                    elif restarting and re.search(restarting, pending):
                        # The device announced its restart: no point waiting for silence.
                        return Dialogue(output, replies, "restarting", answered_at=answered)
                    continue
                if prompt_ok is not None and prompt.search(output[answered:]) \
                        and prompt_ok(output):
                    return Dialogue(output, replies, "prompt", answered_at=answered)
                if self.should_stop is not None and self.should_stop():
                    # Only UNDM stops waiting; what the device is doing is not interrupted.
                    return Dialogue(output, replies, "stopped",
                                    "UNDM stopped waiting on request", answered_at=answered)
                if now - start > timeout:
                    return Dialogue(output, replies, "timeout",
                                    f"not finished after {timeout:.0f} s", answered_at=answered)
                if now - last_data > idle_timeout and not (patient and patient(output)):
                    return Dialogue(output, replies, "timeout",
                                    f"no output for {idle_timeout:.0f} s", answered_at=answered)
                time.sleep(self.poll_interval if poll is None else poll)
        except Exception as e:  # noqa: BLE001 - a closed session is an ending, not a crash
            return Dialogue(output, replies, "closed",
                            f"{type(e).__name__}: {redact_text(str(e))[:200]}",
                            answered_at=answered)

    def _diagnostic(self, op: DeviceOperation, commands: list[str], timeout: float
                    ) -> tuple[OperationResult | None, str]:
        """Run read-only commands one after the other (ping, traceroute, D-128). No
        question is ever answered: a command that asks one ends without an answer."""
        if r := self._need(op):
            return r, ""
        out = ""
        for command in commands:
            talk = self._dialogue(command, [], timeout=timeout, idle_timeout=min(timeout, 30))
            out += talk.output
            if talk.ended != "prompt":
                return OperationResult.failed(
                    op, f"'{command}' did not end at the prompt ({talk.ended}: {talk.detail})",
                    {"device_output": talk.tail}), out
        return None, out

    def _not_requested(self, who: str, what: str, name: str, server_ip: str, detail: str,
                       reply: str) -> tuple[str, dict[str, object]]:
        """Why a device did not fetch a file it was told to, in words, with what is known
        (D-146): where it was told to fetch it, the only address UNDM serves it to, any request
        the server refused (e.g. from another address, as when the BFW translates it, Q-62),
        and what the device printed. Nothing was sent to the device but the command."""
        client = self.target.management_address
        refused_fn = getattr(self.file_server, "refused", None)
        refused = list(refused_fn(name)) if callable(refused_fn) else []
        elsewhere = sorted({r.client for r in refused if r.client != client})
        printed = " ".join(redact_text(reply).split())
        device = who[:1].lower() + who[1:]
        # Its own words say it tried and gave up (e.g. "Download of /x from <this PC> failed:
        # Operation timed out", bench 2026-12-02) or that it started ("% Loading /x from TFTP
        # server <this PC>", 2026-12-03): the request left it and did not arrive (D-147, D-148).
        gave_up = bool(_GAVE_UP.search(printed))
        tried = server_ip in printed and (gave_up or bool(_STARTED.search(printed)))
        parts = [f"UNDM's file server got no request for {what} from {device} "
                 f"({detail or 'it returned to its prompt'}). It was told to fetch "
                 f"tftp://{server_ip}/{name}; UNDM serves it only to {client}."]
        if elsewhere:
            parts.append(f"A request for it came from {', '.join(elsewhere)}, not from {client}: "
                         "something between them changes the device's address (for example "
                         "the BFW translating it). Run the plan at its bench address.")
        elif tried:
            began = "tried to fetch it" if gave_up else f"started fetching it from {server_ip}"
            parts.append(f"{who} {began}, but its request did not reach this PC: "
                         "something on the way drops it, this PC's firewall (inbound UDP 69) "
                         "or, through the BFW, a missing policy that lets the device reach "
                         f"{server_ip}.")
        else:
            parts.append("No request for it reached this PC: check this PC's firewall (inbound "
                         f"UDP 69) and that the device can reach {server_ip}.")
        shown = printed[-300:].rstrip(". ")
        parts.append(f"It printed: {shown}." if shown else "It printed nothing.")
        parts.append("Nothing was changed.")
        diagnostics: dict[str, object] = {
            "device_output": printed[-600:], "unchanged": True, "tried": tried,
            "refused_from": elsewhere, "fetch_from": server_ip, "served_to": client}
        return " ".join(parts), diagnostics

    def _settled_transfer(self, name: str, wait: float = 5.0,
                          since: TransferInfo | None = None) -> TransferInfo | None:
        """The device's latest fetch of ``name``, once the server has finished recording it.

        The device can return to its prompt a moment before the server has processed
        the final acknowledgement, so an unfinished record is given a short grace period.
        ``since`` is the record seen before the command was sent: a second copy of the same
        file must not be mistaken for the first one, so that record counts as no fetch.
        """
        assert self.file_server is not None
        client = self.target.management_address
        deadline = time.monotonic() + wait
        while True:
            record = self.file_server.last_transfer(name, client)
            if record is not None and record is since:
                record = None
            if record is None or record.completed or record.error \
                    or time.monotonic() >= deadline:
                return record
            time.sleep(0.05)

    def _fail(self, op: DeviceOperation, err: Exception) -> OperationResult:
        # Exception text may echo device output; redact before it reaches logs/audit.
        return OperationResult.failed(op, f"{type(err).__name__}: {redact_text(str(err))[:500]}")

    def config_lines(self, config: str) -> list[str]:
        """Lines to send: drop blanks, comments and file headers."""
        skip = [re.compile(p) for p in self.skip_line_patterns]
        return [ln.rstrip() for ln in config.splitlines()
                if ln.strip() and not any(p.search(ln) for p in skip)]

    def expected_lines(self, config: str) -> list[str]:
        lines = [ln.strip() for ln in self.config_lines(config)]
        return [ln for ln in lines if ln.lower() not in _ALWAYS_IGNORED]

    def present_lines(self, running: str) -> set[str]:
        return {ln.strip() for ln in running.splitlines() if ln.strip()}

    def _connect_kwargs(self) -> dict[str, object]:
        """Extra Netmiko arguments for a platform (never logged)."""
        return {}

    # Older SSH methods (SHA-1 key exchanges, SHA-1 RSA and DSA host keys) are offered by
    # some older device firmware only (bench: LIG1014A, D-075). They stay switched off
    # unless a driver's devices need them; a device offering anything newer gets that.
    legacy_ssh_algorithms: ClassVar[bool] = False

    def _algorithm_kwargs(self) -> dict[str, object]:
        if self.legacy_ssh_algorithms:
            return {}
        return {"disabled_algorithms": {
            "kex": ["diffie-hellman-group-exchange-sha1", "diffie-hellman-group14-sha1",
                    "diffie-hellman-group1-sha1"],
            "keys": ["ssh-rsa", "ssh-dss"]}}

    def parse_facts(self, outputs: dict[str, str], prompt: str) -> DeviceFacts:
        raise NotImplementedError

    @staticmethod
    def _search(pattern: str, text: str) -> str | None:
        m = re.search(pattern, text, flags=re.MULTILINE)
        return m.group(1).strip() if m else None

    # -- session --------------------------------------------------------------------
    def connect(self) -> OperationResult:
        op = Op.CHECK_REACHABILITY
        if self._credentials is None:
            return OperationResult.failed(op, "No credentials: attach a credential to the device")
        try:
            from netmiko.exceptions import (
                NetmikoAuthenticationException,
                NetmikoTimeoutException,
                ReadTimeout,
            )
        except ImportError:  # pragma: no cover - dependency is declared
            return OperationResult.failed(op, "netmiko is not installed")
        # What the device printed while the session was prepared, to explain a login that
        # did not reach a prompt (Netmiko scrubs the password; redacted again below).
        seen = io.BytesIO()
        change_to = self._password_change_to
        changed = False
        try:
            conn = self.connection_factory(
                session_log=seen,
                device_type=self.netmiko_device_type,
                host=self.target.management_address,
                port=self.target.port or 22,
                username=self._credentials.username,
                password=self._credentials.password,
                conn_timeout=self.connect_timeout,
                auth_timeout=self.connect_timeout,
                banner_timeout=self.connect_timeout,
                fast_cli=False,
                **self._algorithm_kwargs(),
                **self._connect_kwargs(),
                **({"auto_connect": False} if change_to is not None else {}),
            )
            if change_to is not None:
                # Netmiko's own steps, with the demanded password change answered between
                # the login and the wait for the prompt.
                try:
                    conn._modify_connection_params()
                    conn.establish_connection()
                    changed = self._login_dialogue(conn, change_to)
                    conn._try_session_preparation()
                except Exception:
                    with contextlib.suppress(Exception):
                        conn.disconnect()
                    raise
            self._conn = conn
        except LoginDialogueError as e:
            shown = self._scrub(e.shown, change_to)
            return OperationResult.failed(
                op, f"Logged in, but {e}; it showed: “{shown}”. {self.prompt_hint}",
                {"device_output": shown, "login_accepted": True})
        except NetmikoAuthenticationException:
            user = self._credentials.username if self._credentials else '?'
            return OperationResult.failed(
                op, f"The device refused the login (user '{user}'). If a file that sets "
                    "another password was loaded on it, choose that login as the device's "
                    "login (Stage a system, step 1, or the device page), then try again.",
                {"login_refused": True})
        except NetmikoTimeoutException as e:
            where = f"{self.target.management_address}:{self.target.port or 22}"
            detail = " ".join(redact_text(str(e)).split())
            if "SSHException" in detail or "Incompatible" in detail or "no acceptable" in detail:
                # Netmiko reports a failed SSH handshake as a timeout too (bench, LIG1014A).
                return OperationResult.failed(
                    op, f"The device at {where} answered, but the SSH handshake failed: "
                        f"{detail[-300:]}. It may offer only older SSH methods that this PC's "
                        "SSH library no longer accepts.", {"ssh_handshake": True})
            # In plain words with the bench's usual causes (2026-11-25: a switch set up on the
            # console but not answering); the library's own text stays in the diagnostics.
            return OperationResult.failed(
                op, f"No answer from {self.target.management_address} on port "
                    f"{self.target.port or 22} (SSH). Check that: its network cable is in the "
                    "right port and in the bench switch; this PC's wired adapter has an "
                    "address in the same network; no other connection of this PC (e.g. "
                    "Wi-Fi) uses that network too; the device is switched on and finished "
                    "starting.", {"no_answer": True,
                                  **({"detail": detail[-400:]} if detail else {})})
        except ReadTimeout:
            shown = self._scrub(seen.getvalue().decode("utf-8", "replace"), change_to)[-300:]
            done: dict[str, object] = {}
            if changed and change_to is not None:
                # The password was changed before the prompt was missed: the device now
                # has the new one, so it is the login from here on.
                self._credentials, self._password_change_to = change_to, None
                done = {"password_changed": True}
            return OperationResult.failed(
                op, "Logged in, but the device did not show its command prompt"
                    + (" (after UNDM set the new password it demanded)" if done else "")
                    + (f"; it showed: “{shown}”" if shown else "") + f". {self.prompt_hint}",
                {"device_output": shown, "login_accepted": True, **done})
        except Exception as e:  # noqa: BLE001 - report any transport error cleanly
            return self._fail(op, e)
        with contextlib.suppress(Exception):
            self._conn.session_log = None  # only the login is recorded
        if changed and change_to is not None:
            self._credentials, self._password_change_to = change_to, None
            return OperationResult.success(
                op, {"password_changed": True},
                f"SSH session established ({self.info.os_family}) after setting the new "
                "password the device demanded")
        return OperationResult.success(
            op, message=f"SSH session established ({self.info.os_family})")

    def _scrub(self, text: str, *more: Credentials | None) -> str:
        """Device text for messages: passwords removed, then the usual redaction."""
        for creds in (self._credentials, *more):
            if creds is not None and creds.password:
                text = text.replace(creds.password, "<password>")
        return " ".join(redact_text(text).split())[-600:]

    def disconnect(self) -> None:
        if self._conn is not None:
            with contextlib.suppress(Exception):  # best effort
                self._conn.disconnect()
            self._conn = None

    # -- read-only ------------------------------------------------------------------
    def get_device_facts(self) -> OperationResult:
        op = Op.GET_FACTS
        if r := self._need(op):
            return r
        try:
            outputs = {cmd: self._send(cmd) for cmd in self.facts_commands}
            prompt = str(self._conn.find_prompt())
            facts = self.parse_facts(outputs, prompt)
        except Exception as e:  # noqa: BLE001
            return self._fail(op, e)
        validated = self.parser_validated_on
        facts.extra.update({
            "parser": ("checked against real output: " + "; ".join(validated)
                       + " (best effort elsewhere)") if validated
            else "best_effort_not_lab_verified",
            "raw_output": {k: v[:4000] for k, v in outputs.items()},
        })
        return OperationResult.success(op, facts)

    def get_running_configuration(self) -> OperationResult:
        op = Op.GET_RUNNING_CONFIGURATION
        if r := self._need(op):
            return r
        try:
            return OperationResult.success(op, self._send(self.running_config_command))
        except Exception as e:  # noqa: BLE001
            return self._fail(op, e)

    def backup_configuration(self) -> OperationResult:
        op = Op.BACKUP_CONFIGURATION
        running = self.get_running_configuration()
        if not running.ok:
            return OperationResult.failed(op, running.message)
        text = str(running.data)
        if not text.strip():
            return OperationResult.failed(op, "Device returned an empty configuration")
        ref = "undm-stored-" + hashlib.sha256(text.encode()).hexdigest()[:12]
        return OperationResult.success(
            op, ConfigurationBackup(self.target.device_id, text, ref),
            message="running configuration stored by UNDM (nothing written to the device)",
        )

    # -- impacting ------------------------------------------------------------------
    def apply_configuration(self, config: str, mode: ApplyMode) -> OperationResult:
        op = Op.APPLY_CONFIGURATION
        if mode is not ApplyMode.MERGE:
            return OperationResult.unsupported(op, "Only merge mode is supported over SSH")
        if r := self._need(op):
            return r
        lines = self.config_lines(config)
        if not lines:
            return OperationResult.failed(op, "Nothing to send after removing comments")
        try:
            from netmiko.exceptions import ConfigInvalidException

            output = self._conn.send_config_set(
                lines, error_pattern=self.error_pattern, read_timeout=self.read_timeout)
        except ConfigInvalidException as e:
            return OperationResult.failed(
                op, "Device rejected a configuration line; it may be partially applied",
                {"device_output": redact_text(str(e))[-2000:]})
        except Exception as e:  # noqa: BLE001
            return self._fail(op, e)
        return OperationResult.success(
            op, message=f"{len(lines)} line(s) sent",
            data={"output": redact_text(str(output))[-2000:]})

    def save_configuration(self) -> OperationResult:
        op = Op.SAVE_CONFIGURATION
        if r := self._need(op):
            return r
        try:
            output = self._conn.save_config()
        except Exception as e:  # noqa: BLE001
            return self._fail(op, e)
        return OperationResult.success(op, message="configuration saved",
                                       data={"output": redact_text(str(output))[-500:]})
