"""Device use cases: driver access, read-only operations, config generation."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from undm.configgen.engine import GenerationResult, UnknownPlatformError, generate
from undm.db.models import AuditEvent, ConfigVersion, Device
from undm.domain.intent import DeviceIntent
from undm.domain.operations import DeviceOperation, is_impacting, operation_words
from undm.drivers.base import (
    Capability,
    ConfigFileReport,
    Credentials,
    DeviceDriver,
    DeviceTarget,
)
from undm.drivers.registry import DriverRegistry
from undm.provisioning.console import port_lock
from undm.security import credentials as creds
from undm.services import audit, reach
from undm.services.errors import ConflictError, ForbiddenError, ServiceError
from undm.services.policy import Policy

READ_ONLY_OPERATIONS = frozenset(
    {
        DeviceOperation.CHECK_REACHABILITY,
        DeviceOperation.GET_FACTS,
        DeviceOperation.BACKUP_CONFIGURATION,
        DeviceOperation.GET_FIRMWARE_INFORMATION,
    }
)


def port_off(device: Device) -> dict[str, str] | None:
    """UNDM switched off the device's management port, unsaved, so another device could
    take its address (D-107): it answers again after its next power-on."""
    extra = (device.observed_facts or {}).get("extra") or {}
    value = extra.get("management_port_off") if isinstance(extra, dict) else None
    return dict(value) if isinstance(value, dict) else None


def set_port_off(device: Device, port: str | None) -> None:
    facts = dict(device.observed_facts or {})
    extra = dict(facts.get("extra") or {})
    extra.pop("temporary_address", None)  # D-096's note, no longer used
    if port:
        extra["management_port_off"] = {"port": port, "since": datetime.now(UTC).isoformat()}
    else:
        extra.pop("management_port_off", None)
    facts["extra"] = extra
    device.observed_facts = facts


def login_after_loading_needed(device: Device) -> bool:
    """The device runs on a login its file will replace: a plan that loads the file must
    say which login is valid after loading (D-102)."""
    extra = (device.observed_facts or {}).get("extra") or {}
    return bool(isinstance(extra, dict) and extra.get("login_after_loading_needed"))


def set_login_after_loading_needed(device: Device, needed: bool) -> None:
    facts = dict(device.observed_facts or {})
    extra = dict(facts.get("extra") or {})
    if needed:
        extra["login_after_loading_needed"] = True
    else:
        extra.pop("login_after_loading_needed", None)
    facts["extra"] = extra
    device.observed_facts = facts


def _last_console_port(device: Device) -> tuple[str, datetime] | None:
    """The serial port of the device's last successful console setup or first access, and
    when (read only)."""
    session = object_session(device)
    if session is None:
        return None
    for event in session.scalars(
            select(AuditEvent).where(AuditEvent.target_id == device.id,
                                     AuditEvent.action == "provisioning.console_bootstrap",
                                     AuditEvent.outcome.in_(("bootstrapped",
                                                             "already_configured")))
            .order_by(AuditEvent.timestamp.desc())):
        port = (event.details or {}).get("serial_port")
        if isinstance(port, str) and _CONSOLE_PORT.fullmatch(port) and port != "SIMULATED":
            return port, event.timestamp
    return None


def _first_access_port(device: Device) -> str | None:
    """The serial port of the device's last successful first access, for devices set up
    before UNDM saved the port (v90, D-116). It is the port the person chose then; it is
    saved on the device and audited."""
    found = _last_console_port(device)
    session = object_session(device)
    if found is None or session is None:
        return None
    audit.record(session, "undm", "device.console_port_set", "device", device.id,
                 details={"console_port": found[0],
                          "from": f"first access on {found[1]:%Y-%m-%d %H:%M}"})
    return found[0]


_CONSOLE_PORT = re.compile(r"[A-Za-z0-9_./:\\-]{1,64}")


def read_rule(device: Device, registry: DriverRegistry,
              policy: Policy | None) -> Callable[[reach.Reach], str | None]:
    """The rule for UNDM's own logins to the device, for the way it is reached (D-135): at
    its network address a real device is a production device."""
    simulated = reach.is_simulated(device, registry)

    def rule(where: reach.Reach) -> str | None:
        return reach.production_note(device, where, registry, (policy or Policy()).read_problem(
            device.name, reach.environment_at(device, where, registry), simulated))

    return rule


def build_driver(device: Device, registry: DriverRegistry, via: reach.Via | None = None, *,
                 need: Capability | None = None,
                 allowed: Callable[[reach.Reach], str | None] | None = None,
                 probe: bool = True) -> DeviceDriver:
    """The driver for the device at the address UNDM reaches it at now (D-135)."""
    return build_driver_at(device, registry, via, need=need, allowed=allowed, probe=probe)[0]


def build_driver_at(device: Device, registry: DriverRegistry, via: reach.Via | None = None, *,
                    need: Capability | None = None,
                    allowed: Callable[[reach.Reach], str | None] | None = None,
                    probe: bool = True) -> tuple[DeviceDriver, reach.Reach]:
    """The driver and the way UNDM reaches the device: its network address or its bench
    address, the first that answers (``reach.reach_of``; ``need`` and ``allowed`` narrow the
    ways; without ``probe`` nothing is sent, for a driver that only prepares text). The only
    place a ``DeviceTarget`` is made. A way that is not permitted raises ForbiddenError."""
    where = reach.reach_of(device, registry, via, need=need, allowed=allowed, probe=probe)
    if where.forbidden:
        raise ForbiddenError(where.problem or f"{device.name}: not permitted")
    if where.problem:
        raise ServiceError(where.problem)
    if where.driver_id not in registry:
        raise ServiceError(f"Unknown driver {where.driver_id!r}")
    driver_cls = registry.get(where.driver_id)
    caps = driver_cls.info.capabilities
    console_only = Capability.SERIAL_CONSOLE in caps and Capability.SSH not in caps
    if not where.address:
        if not console_only:
            raise ServiceError(where.problem or f"Device {device.name} has no management address")
        if Capability.CONFIGURATION_APPLY not in caps:
            raise ServiceError(
                f"{device.name} is reached over its console cable only: use Console setup. "
                "It has no network address for UNDM to test or read.")
        if not driver_cls.info.simulated and not device.console_port:
            device.console_port = _first_access_port(device)
        if not driver_cls.info.simulated and not device.console_port:
            raise ServiceError(
                f"{device.name} is reached over its console cable: say which serial port of "
                "this PC it is on (the one chosen in Console setup, e.g. COM3): Edit on its "
                "device page, Console port. Its first access saves it from now on.")
    credentials: Credentials | None = None
    if device.credential_ref is not None:
        try:
            credentials = creds.resolve(device.credential_ref.provider,
                                        device.credential_ref.locator)
        except creds.CredentialResolutionError as e:
            raise ServiceError(str(e)) from e
    elif not driver_cls.info.simulated and Capability.GUIDED_STAGING not in caps:
        raise ServiceError(
            f"{device.name} has no login chosen: choose it on its device page (Overview, "
            "Login) or in Stage a system, step 1. Logins are added in Settings → Logins.")
    target = DeviceTarget(device.id, where.address, where.port,
                          console_port=device.console_port)
    return registry.create(where.driver_id, target, credentials), where


def _caps_of(registry: DriverRegistry, driver_id: str) -> list[str]:
    return (sorted(c.value for c in registry.get(driver_id).capabilities())
            if driver_id in registry else [])


def connection(device: Device, registry: DriverRegistry) -> dict[str, Any]:
    """How UNDM reaches the device, for the screens (menu, web link, Copy address): the way
    that answered last, else the first it tries, with every way it has (D-135). Nothing is
    sent: the screens never wait for a device."""
    where = reach.reach_of(device, registry, probe=False)
    last = reach.last_used(device.id)
    return {"via": where.via, "address": where.address, "port": where.port,
            "driver_id": where.driver_id, "capabilities": _caps_of(registry, where.driver_id),
            "problem": where.problem, "answered": last == where.via,
            "paths": [{"via": r.via, "address": r.address, "port": r.port,
                       "driver_id": r.driver_id, "console": r.console, "problem": r.problem,
                       "capabilities": _caps_of(registry, r.driver_id)}
                      for r in reach.paths(device, registry)]}


# Where a person sets each setting a file can require (D-139): the words and the Settings tab.
SETTING_PLACES = {"certificate_subject": ("Settings → Certificate", "certificate")}


def missing_settings(session: Session, device: Device,
                     report: Any) -> list[dict[str, str]]:
    """The settings a file requires that are not set yet for its device's system: the name,
    why the file needs it, and where it is set. Read before a plan is made (D-139)."""
    from undm.db.models import Project
    from undm.services import app_settings

    if report is None:
        return []
    project = session.get(Project, device.project_id)
    out: list[dict[str, str]] = []
    for name, why in getattr(report, "required_settings", {}).items():
        value = (app_settings.effective_certificate(session, project)
                 if name == "certificate_subject" else getattr(project, name, None))
        if not value:
            where, tab = SETTING_PLACES.get(name, (name, ""))
            out.append({"name": name, "why": why, "where": where, "tab": tab})
    return out


def known_addresses(device: Device) -> list[tuple[str, str]]:
    """The device's addresses, for masking text that is shared."""
    return [("ip", a) for a in (device.management_address, device.network_address) if a]


def latest_config(session: Session, device_id: str, kind: str) -> ConfigVersion | None:
    return session.scalars(
        select(ConfigVersion)
        .where(ConfigVersion.device_id == device_id, ConfigVersion.kind == kind)
        .order_by(ConfigVersion.created_at.desc())
        .limit(1)
    ).first()


MAX_IMPORT_BYTES = 2 * 1024 * 1024
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._ -]")


def import_config(
    session: Session, device: Device, registry: DriverRegistry, actor: str,
    filename: str, text: str,
) -> ConfigVersion:
    """Store a user-supplied configuration file as an immutable, unvalidated version.

    The text is normalised (BOM removed, CRLF -> LF) but otherwise kept exactly as
    supplied. It is NOT checked against intent; it is deployed as-is if selected.
    """
    if len(text.encode()) > MAX_IMPORT_BYTES:
        raise ServiceError(f"Configuration file is larger than {MAX_IMPORT_BYTES // 1024} KiB")
    if "\x00" in text:
        raise ServiceError("File looks binary; import a plain-text configuration file")
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise ServiceError("Configuration file is empty")
    if not text.endswith("\n"):
        text += "\n"
    safe_name = _SAFE_NAME.sub("_", filename.strip())[:120] or "imported.cfg"
    platform = registry.get(device.driver_id).info.platform if device.driver_id in registry else ""
    version = ConfigVersion(
        device_id=device.id, kind="imported", text=text,
        sha256=hashlib.sha256(text.encode()).hexdigest(), platform=platform,
        verification="user_supplied_not_validated", reference=safe_name, created_by=actor,
    )
    session.add(version)
    session.flush()
    report = inspect_config(session, version, registry)
    audit.record(session, actor, "config.import", "device", device.id, details={
        "filename": safe_name, "bytes": len(text.encode()), "lines": text.count("\n"),
        "sha256": version.sha256, "file_type": report.file_type if report else "",
    })
    return version


def inspect_config(session: Session, version: ConfigVersion,
                   registry: DriverRegistry) -> ConfigFileReport | None:
    """What an imported file is, according to the device's driver (offline)."""
    if version.kind != "imported":
        return None
    device = session.get(Device, version.device_id)
    if device is None or device.driver_id not in registry:
        return None
    return registry.get(device.driver_id).inspect_config_file(version.text)


def generate_config(
    session: Session, device: Device, registry: DriverRegistry, actor: str
) -> tuple[GenerationResult, ConfigVersion | None]:
    if device.intent is None:
        raise ConflictError(f"{device.name} has no intended settings: fill them in on its Intended "
                            "settings tab, or make its file from the team's template (Stage a "
                            "system, step 2)")
    intent = DeviceIntent.model_validate(device.intent)
    platform = registry.get(device.driver_id).info.platform
    try:
        result = generate(intent, platform)
    except UnknownPlatformError:
        raise ConflictError(
            f"No configuration template exists for {platform}; import a configuration "
            "file for this device instead") from None
    version = None
    if result.ok:
        assert result.text is not None and result.sha256 is not None
        version = ConfigVersion(
            device_id=device.id, kind="generated", text=result.text, sha256=result.sha256,
            platform=platform, template_version=result.template_version,
            verification=result.verification.value, created_by=actor,
        )
        session.add(version)
        session.flush()
    audit.record(
        session, actor, "config.generate", "device", device.id,
        "success" if result.ok else "rejected",
        {"platform": platform, "issues": [asdict(i) for i in result.issues]},
    )
    return result, version


def run_read_only_operation(
    session: Session, device: Device, op: DeviceOperation, registry: DriverRegistry, actor: str,
    policy: Policy | None = None,
) -> dict[str, Any]:
    if op in (DeviceOperation.PING, DeviceOperation.TRACEROUTE):
        raise ConflictError("Ping and traceroute take an address: use the device's "
                            "Troubleshoot tab")
    if op in (DeviceOperation.DISCOVER_SERVICES, DeviceOperation.NETCONF_HELLO):
        raise ConflictError("Its management services are read from its device menu: "
                            "Find its management services")
    if is_impacting(op) or op not in READ_ONLY_OPERATIONS:
        raise ForbiddenError(
            f"To {operation_words(op)}, UNDM changes the device, so it is done by an approved plan "
            "(the device menu, Make a plan…)"
        )
    driver, where = build_driver_at(device, registry,
                                    allowed=read_rule(device, registry, policy))
    now = datetime.now(UTC)
    try:
        conn = driver.connect()
        if not conn.ok:
            message = conn.message + reach.no_answer_note(where)
            audit.record(session, actor, f"device.{op.value}", "device", device.id, "failed",
                         {"message": message, "via": where.via})
            out: dict[str, Any] = {"status": conn.status.value, "message": message,
                                   "via": where.via, "address": where.address}
            if conn.diagnostics.get("login_refused"):
                out["login_refused"] = True
            return out
        device.last_connection_at = now
        if port_off(device) and where.via == "bench":
            # It answers at its bench address again: switched off and on since (D-107).
            set_port_off(device, None)
            audit.record(session, actor, "device.management_port_on", "device", device.id)
        if op is DeviceOperation.CHECK_REACHABILITY:
            result = conn
            payload: Any = None
        elif op is DeviceOperation.GET_FACTS:
            result = driver.get_device_facts()
            payload = asdict(result.data) if result.ok else None
            if result.ok:
                pending = login_after_loading_needed(device)
                device.observed_facts = payload
                if pending:
                    set_login_after_loading_needed(device, True)
                device.facts_retrieved_at = now
        elif op is DeviceOperation.BACKUP_CONFIGURATION:
            result = driver.backup_configuration()
            payload = None
            if result.ok:
                backup = result.data
                v = ConfigVersion(
                    device_id=device.id, kind="backup", text=backup.text,
                    sha256=hashlib.sha256(backup.text.encode()).hexdigest(),
                    reference=backup.reference, created_by=actor,
                )
                session.add(v)
                session.flush()
                device.last_backup_at = now
                payload = {"config_version_id": v.id, "reference": backup.reference}
        else:
            result = driver.get_firmware_information()
            payload = result.data
    finally:
        driver.disconnect()
    audit.record(session, actor, f"device.{op.value}", "device", device.id,
                 result.status.value, {"message": result.message, "via": where.via,
                                       "address": where.address})
    return {"status": result.status.value, "message": result.message, "data": payload,
            "via": where.via, "address": where.address}


def sanitized_diagnostics(session: Session, device: Device, registry: DriverRegistry,
                          actor: str) -> str:
    """Shareable report of what UNDM last read from the device (no device contact)."""
    from datetime import UTC, datetime

    from undm.security.sanitize import new_mapper, sanitize

    facts = dict(device.observed_facts or {})
    extra = dict(facts.pop("extra", {}) or {})
    raw = dict(extra.pop("raw_output", {}) or {})
    known = [("hostname", device.name), ("hostname", str(facts.get("hostname") or "")),
             ("serial", str(facts.get("serial_number") or "")), *known_addresses(device)]
    mapper = new_mapper()

    def s(text: object) -> str:
        return sanitize(str(text), known, mapper)

    driver = registry.get(device.driver_id).info if device.driver_id in registry else None
    lines = [
        "UNDM sanitized diagnostics",
        f"generated: {datetime.now(UTC).isoformat(timespec='seconds')}",
        f"driver: {device.driver_id}"
        + (f" ({driver.maturity.value}, {driver.os_family})" if driver else ""),
        f"environment: {device.environment}",
        f"declared: {device.manufacturer} {device.model} / {device.os_family}",
        f"facts retrieved: {device.facts_retrieved_at or 'never'}",
        "",
        "== parsed facts ==",
        *[f"{k}: {s(v)}" for k, v in facts.items()],
        *[f"{k}: {s(v)}" for k, v in extra.items()],
    ]
    for command, output in raw.items():
        lines += ["", f"== raw output: {command} ==", s(output).rstrip()]
    if not raw:
        lines += ["", "(no raw command output stored: run Read information first)"]
    lines += ["", "Masking is automatic and best effort. Review before sharing."]
    audit.record(session, actor, "device.diagnostics.export", "device", device.id)
    return "\n".join(lines) + "\n"


# -- an SSH window on this PC (D-098) ------------------------------------------------------

_ADDRESS = re.compile(r"^[A-Za-z0-9.:-]{1,253}$")
_USER = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def ssh_command(device: Device, registry: DriverRegistry) -> list[str]:
    """The command that opens an SSH session to the device. The password is never in it:
    the person types it in the window."""
    if device.driver_id in registry and registry.get(device.driver_id).info.simulated:
        raise ConflictError("A simulated device has no SSH server to open")
    where = reach.reach_of(device, registry, need=Capability.SSH)
    if not reach.paths(device, registry, need=Capability.SSH):
        raise ConflictError(f"UNDM does not reach {device.name} over SSH: open its console "
                            "window or its web page instead")
    address = where.address
    if where.problem:
        raise ConflictError(where.problem)
    if not address or not _ADDRESS.match(address) or address.startswith("-"):
        raise ConflictError(f"{device.name} has no usable management address")
    user = "admin"
    if device.credential_ref is not None:
        try:
            user = creds.resolve(device.credential_ref.provider,
                                 device.credential_ref.locator).username or user
        except creds.CredentialResolutionError as e:
            raise ServiceError(str(e)) from e
    if not _USER.match(user):
        raise ConflictError("The login's user name cannot be passed to the SSH program")
    port = where.port or 22
    # A window whose SSH program cannot connect closes at once (D-136): check the port first
    # (a TCP connection only; nothing is sent).
    if not reach.answers(address, port):
        where_word = "its network address" if where.via == "network" else "its bench address"
        raise ConflictError(
            f"Nothing answers on port {port} at {address} ({device.name}'s SSH, at {where_word}), "
            "so an SSH window would close at once. Check that this PC reaches it "
            + ("through the BFW" if where.via == "network" else "on the bench")
            + " and that SSH is on there; its console window works without it.")
    reach.remember(device.id, where.via)
    # Bench units are reset and re-used at the same addresses, so their host keys change
    # often: like UNDM's own sessions, this window does not keep or check them (D-098).
    # A model may need an option the client switches off by default, as its unit showed on
    # the bench (D-137).
    extra = (list(registry.get(where.driver_id).ssh_window_options)
             if where.driver_id in registry else [])
    return ["ssh", "-o", "StrictHostKeyChecking=no", "-o",
            f"UserKnownHostsFile={os.devnull}", *extra, "-p", str(port), f"{user}@{address}"]


def held(what: str, argv: list[str]) -> list[str]:
    """``argv`` run through ``undm.window``: its window stays open with the program's last
    message when it ends (D-136)."""
    return [sys.executable, "-m", "undm.window", what, *argv]


def launch_window(argv: list[str]) -> None:
    """Start the SSH program in a new window on this PC (Windows only); the window stays
    open when the session ends, with its last message (D-136)."""
    if os.name != "nt":
        raise ConflictError("Opening an SSH window is available when UNDM runs on Windows "
                            "(the bench PC)")
    exe = shutil.which("ssh") or os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"),
                                              "System32", "OpenSSH", "ssh.exe")
    if not os.path.exists(exe):
        raise ConflictError("Windows' SSH program (OpenSSH client) is not installed on "
                            "this PC")
    subprocess.Popen(held("The SSH session", [exe, *argv[1:]]),  # noqa: S603 - checked
                     creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))


def open_ssh(session: Session, device: Device, registry: DriverRegistry,
             actor: str) -> dict[str, str]:
    argv = ssh_command(device, registry)
    launch_window(argv)
    address = argv[-1].split("@", 1)[1]
    audit.record(session, actor, "device.session_opened", "device", device.id,
                 details={"program": "ssh", "address": address})
    return {"command": " ".join(argv), "address": address}


# -- a console window on this PC (D-118) ---------------------------------------------------

def _putty() -> str | None:
    found = shutil.which("putty")
    if found:
        return found
    for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)")):
        path = os.path.join(base, "PuTTY", "putty.exe") if base else ""
        if path and os.path.exists(path):
            return path
    return None


# Speeds a serial console can be set to (the person may type another model's speed).
CONSOLE_SPEEDS = (1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200)


def console_settings(device: Device, registry: DriverRegistry, *, port: str | None = None,
                     speed: int | None = None) -> tuple[str | None, int | None, str]:
    """The COM port and speed for the device's console window (D-126), and where the
    speed comes from: the one chosen, else the device's saved one, else the one its model's
    driver documents (with its source); the port likewise, else its last console setup."""
    driver_cls = registry.get(device.driver_id) if device.driver_id in registry else None
    last = _last_console_port(device)
    chosen_port = port or device.console_port or (last[0] if last else None)
    if speed:
        return chosen_port, speed, "chosen now"
    if device.console_speed:
        return chosen_port, device.console_speed, "saved for this device"
    if driver_cls is not None and driver_cls.console_speed:
        return chosen_port, driver_cls.console_speed, driver_cls.console_speed_source or "its model"
    return chosen_port, None, ""


def console_command(device: Device, registry: DriverRegistry, *, port: str | None = None,
                    speed: int | None = None) -> tuple[str, list[str], str, int]:
    """(program, command, port, speed) that opens a terminal on the device's console cable,
    for any real device (D-126, amends D-118). PuTTY when it is installed ("-serial",
    "-sercfg" from PuTTY's manual), else pySerial's own terminal (miniterm, installed with
    UNDM). Nothing is typed into it by UNDM."""
    if device.driver_id not in registry:
        raise ServiceError(f"Unknown driver {device.driver_id!r}")
    if registry.get(device.driver_id).info.simulated:
        raise ConflictError("A simulated device has no console to open")
    chosen_port, chosen_speed, _source = console_settings(device, registry, port=port,
                                                          speed=speed)
    if not chosen_port:
        raise ConflictError(f"Choose the COM port of this PC that {device.name}'s console cable "
                            "is on.")
    if chosen_port == "SIMULATED" or not _CONSOLE_PORT.fullmatch(chosen_port) \
            or chosen_port.startswith("-"):
        raise ConflictError("That console port cannot be passed to a terminal program")
    if not chosen_speed:
        raise ConflictError(f"Choose the console speed of {device.name}: UNDM has no documented "
                            "speed for its model.")
    if chosen_speed not in CONSOLE_SPEEDS:
        raise ConflictError(f"{chosen_speed} is not a console speed UNDM offers "
                            f"({', '.join(map(str, CONSOLE_SPEEDS))})")
    if port_lock(chosen_port).locked():
        raise ConflictError(f"UNDM is using {chosen_port} now (Console setup or a plan): open the "
                            "window when it has finished.")
    putty = _putty()
    if putty:
        return ("putty", [putty, "-serial", chosen_port, "-sercfg", f"{chosen_speed},8,n,1,N"],
                chosen_port, chosen_speed)
    return ("miniterm", [sys.executable, "-m", "serial.tools.miniterm", chosen_port,
                         str(chosen_speed)], chosen_port, chosen_speed)


def save_console_settings(session: Session, device: Device, port: str | None,
                          speed: int | None, actor: str, why: str) -> None:
    """Keep the console port and speed used, so the next window opens with them."""
    changes: dict[str, object] = {}
    if port and port != "SIMULATED" and port != device.console_port:
        changes["console_port"] = port
        device.console_port = port
    if speed and speed != device.console_speed:
        changes["console_speed"] = speed
        device.console_speed = speed
    if changes:
        audit.record(session, actor, "device.console_port_set", "device", device.id,
                     details={**changes, "from": why})


def launch_console(argv: list[str]) -> None:
    """Start the terminal program in a new window on this PC (Windows only)."""
    if os.name != "nt":
        raise ConflictError("Opening a console window is available when UNDM runs on Windows "
                            "(the bench PC)")
    subprocess.Popen(argv,  # noqa: S603 - fixed programs, checked arguments
                     creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))


def open_console(session: Session, device: Device, registry: DriverRegistry,
                 actor: str, *, port: str | None = None,
                 speed: int | None = None) -> dict[str, str | int]:
    program, argv, used_port, used_speed = console_command(device, registry, port=port,
                                                           speed=speed)
    # pySerial's terminal runs in a console window: kept open when it ends (D-136). PuTTY
    # has its own window.
    launch_console(held("The console session", argv) if program == "miniterm" else argv)
    # What the person chose is kept; a port found from its last console setup too.
    save_console_settings(session, device, used_port if port or not device.console_port
                          else None, speed, actor, "console window")
    audit.record(session, actor, "device.session_opened", "device", device.id,
                 details={"program": program, "console_port": used_port,
                          "console_speed": used_speed})
    return {"program": program, "console_port": used_port, "console_speed": used_speed,
            "command": " ".join(argv)}


# -- reachability of a system's devices (D-099) --------------------------------------------

def reachability(session: Session, project_id: str,
                 registry: DriverRegistry) -> list[dict[str, str]]:
    """For each device: does its management port accept a TCP connection now, at its network
    address or else at its bench address (D-135)? No login, nothing sent. The way that
    answers is remembered for the screens. Simulated devices are reported as such."""
    from concurrent.futures import ThreadPoolExecutor

    devices = list(session.scalars(select(Device).where(Device.project_id == project_id)))
    # The ways are worked out here (they read the BFW's files); only the probes run in threads.
    items = [(d.id, reach.is_simulated(d, registry),
              [r for r in reach.paths(d, registry) if r.problem is None and not r.console])
             for d in devices]

    def check(item: tuple[str, bool, list[reach.Reach]]) -> dict[str, str]:
        device_id, simulated, ways = item
        if not ways:
            return {"device_id": device_id, "address": "", "state": "no_address",
                    "via": "bench"}
        if simulated:
            return {"device_id": device_id, "address": ways[0].address, "state": "simulated",
                    "via": ways[0].via}
        for r in ways:
            if reach.answers(r.address, reach.probe_port(r, registry)):
                reach.remember(device_id, r.via)
                return {"device_id": device_id, "address": r.address, "state": "answers",
                        "via": r.via}
        return {"device_id": device_id, "address": ways[0].address, "state": "no_answer",
                "via": ways[0].via}

    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(check, items))


# -- one device's log (D-099) ---------------------------------------------------------------

def device_log(session: Session, device: Device, limit: int = 500) -> list[dict[str, Any]]:
    """Everything UNDM recorded about one device, newest first: audit entries (console
    setups, tests, renames, plans) and the events of its plans."""
    from undm.db.models import AuditEvent, DeploymentEventRecord, DeploymentRecord

    rows: list[dict[str, Any]] = []
    for a in session.scalars(select(AuditEvent).where(AuditEvent.target_id == device.id)
                             .order_by(AuditEvent.timestamp.desc()).limit(limit)):
        details = dict(a.details or {})
        text = str(details.get("message") or "")
        rows.append({"time": a.timestamp, "source": "audit", "kind": a.action,
                     "status": a.outcome or "", "message": text, "actor": a.actor,
                     "plan_id": details.get("deployment")})
    events = session.execute(
        select(DeploymentEventRecord, DeploymentRecord.kind)
        .join(DeploymentRecord, DeploymentRecord.id == DeploymentEventRecord.deployment_id)
        .where(DeploymentEventRecord.device_id == device.id)
        .order_by(DeploymentEventRecord.timestamp.desc()).limit(limit))
    for e, kind in events:
        rows.append({"time": e.timestamp, "source": "plan", "kind": f"{kind}.{e.stage}",
                     "status": e.status, "message": e.message, "actor": "",
                     "plan_id": e.deployment_id})
    rows.sort(key=lambda r: _aware(r["time"]), reverse=True)
    return rows[:limit]


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)
