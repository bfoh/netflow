"""How UNDM reaches a device: at its network address or at its bench address (D-125, D-135).

Each device keeps its bench address (``management_address``, the one it has on the staging
bench) and, after staging, its network address (``network_address``, the one its file gives
it, reached through the system's BFW). UNDM reaches it at either, never one instead of the
other (D-135, product owner 2026-11-30): it tries the network address first, then the bench
address (or the console cable), and uses the first whose management port answers. Every
connection UNDM makes, and every window it opens, takes its address, port and driver from
:func:`reach_of`; nothing else reads those fields to connect.

Two rules come with the network address:
- UNDM tries a real device's network address only when this PC reaches it from inside a
  network of the BFW, as its file gives them (:func:`through_bfw`, read offline, nothing
  sent). Elsewhere (on the bench, with a default route to another network) the same address
  may belong to a stranger, which must not get the device's login.
- A real device reached at its network address may be on a live site, so the rules for
  production devices apply to that connection (:func:`environment_at`): UNDM's own logins
  need ``UNDM_ALLOW_PRODUCTION_READ_ONLY``; changes need ``UNDM_ALLOW_PRODUCTION_DEPLOYMENTS``
  and the real-device switch. At its bench address its own environment applies.
"""

from __future__ import annotations

import ipaddress
import threading
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from undm.db.models import (
    ConfigVersion,
    DeploymentRecord,
    DeploymentTargetRecord,
    Device,
    Project,
)
from undm.domain.enums import DeviceCategory, DeviceEnvironment
from undm.drivers.base import Capability
from undm.drivers.registry import DriverRegistry
from undm.services import audit
from undm.services.errors import ConflictError, NotFoundError

Via = Literal["bench", "network"]
VIAS: tuple[Via, ...] = ("network", "bench")  # the order UNDM tries them in
PROBE_TIMEOUT = 1.5  # seconds for one TCP connection to a management port


@dataclass(frozen=True)
class Reach:
    via: Via
    address: str  # "" when it has none there (or over its console cable)
    port: int | None
    driver_id: str
    problem: str | None = None  # why UNDM cannot reach it this way
    console: bool = False  # over its console cable: no address, nothing to probe
    no_answer: tuple[str, ...] = ()  # addresses tried before this one that did not answer
    forbidden: bool = False  # ``problem`` is a rule that forbids it (e.g. production)


def network_driver_id(device: Device, registry: DriverRegistry) -> str:
    """The driver for the device at its network address: its driver's network driver where
    one is declared and known, else its own."""
    if device.driver_id in registry:
        other = registry.get(device.driver_id).network_driver_id
        if other and other in registry:
            return other
    return device.driver_id


def is_simulated(device: Device, registry: DriverRegistry) -> bool:
    return device.driver_id in registry and registry.get(device.driver_id).info.simulated


def _caps(registry: DriverRegistry, driver_id: str) -> frozenset[Capability]:
    return registry.get(driver_id).info.capabilities if driver_id in registry else frozenset()


def _console_only(registry: DriverRegistry, driver_id: str) -> bool:
    caps = _caps(registry, driver_id)
    return Capability.SERIAL_CONSOLE in caps and Capability.SSH not in caps


def probe_port(where: Reach, registry: DriverRegistry) -> int:
    """The management port UNDM checks: the device's own, else its driver's usual one."""
    if where.port:
        return where.port
    return (registry.get(where.driver_id).default_management_port
            if where.driver_id in registry else 22)


# -- through the BFW ------------------------------------------------------------------------

def _pc_address_towards(address: str) -> str | None:
    """This PC's own address on the way to ``address`` (nothing is sent)."""
    from undm.transfer.hub import local_address_towards

    try:
        return local_address_towards(address)
    except OSError:
        return None


# Patched by the tests: which of this PC's addresses the system's routing picks.
pc_address_towards: Callable[[str], str | None] = _pc_address_towards


def bfw_networks(session: Session, project: Project,
                 registry: DriverRegistry) -> list[ipaddress.IPv4Network]:
    """The networks of the system's BFW, as its files give its interfaces (its bench network
    included: a PC on that port with a route through the BFW reaches the others through it)."""
    gateway = default_gateway(project)
    if gateway is None:
        return []
    nets = [_network_of(c.address, c.prefix) for c in _candidates(session, gateway, registry)[3]]
    return [n for n in nets if n is not None and 8 <= n.prefixlen < 32]


def through_bfw(device: Device, registry: DriverRegistry) -> str | None:
    """None when this PC reaches the device's network address from inside a network of its
    system's BFW; else why UNDM does not try that address (read offline, nothing sent)."""
    project = device.project
    address = device.network_address or ""
    session = object_session(device)
    if project is None or session is None or not address:
        return "No network address."
    gateway = default_gateway(project)
    if gateway is None:
        return "Choose the system's BFW on its In the network tab first."
    nets = bfw_networks(session, project, registry)
    if not nets:
        return (f"UNDM reads no networks from {gateway.name}'s file, so it cannot tell that "
                "this PC is connected to the BFW.")
    pc = pc_address_towards(address)
    if pc is None:
        return f"This PC has no route to {address}."
    try:
        inside = any(ipaddress.IPv4Address(pc) in n for n in nets)
    except ValueError:
        inside = False  # not an IPv4 address of this PC: not through the BFW
    if inside:
        return None
    return (f"This PC ({pc} on the way to {address}) is not in a network of {gateway.name} "
            "(the BFW): connect it to a port of the BFW to use network addresses.")


# -- the ways to a device and the one UNDM uses ------------------------------------------------

def paths(device: Device, registry: DriverRegistry, *,
          need: Capability | None = None) -> list[Reach]:
    """The ways UNDM can reach the device, in the order it tries them: its network address,
    then its bench address (or its console cable). With ``need``, only the ways whose driver
    has that capability (the modem's configuration is loaded over its console). A way UNDM
    does not try carries its reason in ``problem``."""
    simulated = is_simulated(device, registry)
    out: list[Reach] = []
    if device.network_address:
        driver_id = network_driver_id(device, registry)
        if simulated or not _console_only(registry, driver_id):
            out.append(Reach("network", device.network_address, device.management_port,
                             driver_id,
                             None if simulated else through_bfw(device, registry)))
    console = _console_only(registry, device.driver_id) and not device.management_address
    if device.management_address or console or not out:
        out.append(Reach("bench", device.management_address or "", device.management_port,
                         device.driver_id,
                         None if device.management_address or console else
                         f"Device {device.name} has no management address",
                         console=console))
    if need is not None:
        out = [r for r in out if need in _caps(registry, r.driver_id)]
    return out


# Patched by the tests: nothing in the test suite opens a real connection.
def _answers(address: str, port: int) -> bool:
    from undm.drivers.ssh.base import tcp_port_open

    return tcp_port_open(address, port, timeout=PROBE_TIMEOUT)


answers: Callable[[str, int], bool] = _answers

_last: dict[str, Via] = {}  # device id -> the way that last answered (this process only)
_last_lock = threading.Lock()


def last_used(device_id: str) -> Via | None:
    with _last_lock:
        return _last.get(device_id)


def remember(device_id: str, via: Via) -> None:
    with _last_lock:
        _last[device_id] = via


def forget(device_id: str) -> None:
    with _last_lock:
        _last.pop(device_id, None)


def reach_of(device: Device, registry: DriverRegistry, via: Via | None = None, *,
             need: Capability | None = None,
             allowed: Callable[[Reach], str | None] | None = None,
             probe: bool = True) -> Reach:
    """How UNDM reaches the device now (D-135): the first of :func:`paths` that is usable,
    permitted (``allowed`` returns why not, e.g. the production rules) and answers on its
    management port. Without ``probe`` nothing is sent: the way that answered last, else the
    first. ``via`` asks for one way only. Simulated devices are not probed."""
    options = paths(device, registry, need=need)
    if via is not None:
        options = [r for r in options if r.via == via]
    if not options:
        what = f" with {need.value.removeprefix('supports_').replace('_', ' ')}" if need else ""
        return Reach(via or "bench", "", device.management_port, device.driver_id,
                     f"UNDM has no way to reach {device.name}{what}"
                     + (f" at its {via} address" if via else ""))
    usable = [r for r in options if r.problem is None]
    if not usable:
        return options[0]
    reasons = {r.via: allowed(r) if allowed is not None else None for r in usable}
    permitted = [r for r in usable if reasons[r.via] is None]

    def refused(r: Reach) -> Reach:
        return replace(r, problem=reasons[r.via], forbidden=True)

    last = last_used(device.id)
    if len(usable) == 1 or not probe or is_simulated(device, registry):
        if not permitted:
            return refused(usable[0])
        if is_simulated(device, registry):
            return permitted[0]
        return next((r for r in permitted if r.via == last), permitted[0])
    silent: list[str] = []
    answered_refused: Reach | None = None
    for r in usable:
        if r.console or answers(r.address, probe_port(r, registry)):
            remember(device.id, r.via)
            if reasons[r.via] is None:
                return replace(r, no_answer=tuple(silent))
            answered_refused = answered_refused or refused(r)
            continue
        silent.append(r.address)
    if answered_refused is not None or not permitted:
        # It answers only where a rule forbids it (or no way is permitted): say the rule.
        return answered_refused or refused(usable[0])
    fallback = next((r for r in permitted if r.via == last), permitted[0])
    return replace(fallback, no_answer=tuple(a for a in silent if a != fallback.address))


def environment_at(device: Device, where: Reach, registry: DriverRegistry) -> str:
    """The environment whose rules a connection follows: a real device reached at its network
    address may be on a live site, so it is production there (D-135); else its own."""
    if where.via == "network" and not is_simulated(device, registry):
        return DeviceEnvironment.PRODUCTION.value
    return device.environment


def production_note(device: Device, where: Reach, registry: DriverRegistry,
                    problem: str | None) -> str | None:
    """A rule's refusal, saying why a lab device counts as production at its network
    address (D-135)."""
    if problem is None or environment_at(device, where, registry) == device.environment:
        return problem
    return (f"At its network address ({where.address}) {device.name} may be on a live site, so "
            f"UNDM applies the rules for production devices there. {problem}")


def no_answer_note(where: Reach) -> str:
    """What else UNDM tried, for a failed connection's message."""
    if not where.no_answer:
        return ""
    return (" (UNDM also tried " + ", ".join(where.no_answer)
            + ": no answer on its management port)")


# -- a device's network address -------------------------------------------------------------

def check_network_address(value: str) -> str:
    """One IPv4 unicast address, as typed or read from a file."""
    text = value.strip()
    try:
        ip = ipaddress.IPv4Address(text)
    except ValueError as e:
        raise ConflictError(f"'{text}' is not an IPv4 address (for example 198.51.100.10)") \
            from e
    if (ip.is_multicast or ip.is_unspecified or ip.is_loopback or ip.is_link_local
            or ip.is_reserved or text.endswith(".255")):
        raise ConflictError(f"{text} cannot be a device's address")
    return str(ip)


def set_network_address(session: Session, device: Device, address: str | None, actor: str,
                        *, source: dict[str, object] | None = None) -> Device:
    """Set (or clear, with None or "") the device's network address. ``source`` says where
    it came from (a file and line, or typed) and is kept in the audit."""
    if device.locked_by_deployment_id:
        raise ConflictError("Device is locked by a running plan")
    value = check_network_address(address) if address and address.strip() else None
    if value is not None:
        clash = session.scalars(select(Device.name).where(
            Device.project_id == device.project_id, Device.id != device.id,
            Device.network_address == value)).first()
        if clash:
            raise ConflictError(f"{clash} of this system already has {value} as its network "
                                "address")
    before = device.network_address
    device.network_address = value
    session.flush()
    forget(device.id)
    if before != value:
        audit.record(session, actor, "device.network_address_set", "device", device.id,
                     details={"from": before, "to": value, **(source or {"source": "typed"})})
    return device


# -- the system's BFW -----------------------------------------------------------------------

def default_gateway(project: Project) -> Device | None:
    """The BFW: the one chosen, else the system's only firewall."""
    if project.network_gateway_id:
        chosen = next((d for d in project.devices if d.id == project.network_gateway_id), None)
        if chosen is not None:
            return chosen
    firewalls = [d for d in project.devices if d.category == DeviceCategory.FIREWALL.value]
    return firewalls[0] if len(firewalls) == 1 else None


def set_gateway(session: Session, project: Project, gateway_device_id: str,
                actor: str) -> Project:
    """Choose the system's BFW: the FortiGate this PC is connected to in the network."""
    gateway = next((d for d in project.devices if d.id == gateway_device_id), None)
    if gateway is None:
        raise NotFoundError("The BFW must be a device of this system")
    before = project.network_gateway_id
    project.network_gateway_id = gateway.id
    session.flush()
    if before != gateway.id:
        audit.record(session, actor, "system.gateway_set", "project", project.id,
                     details={"gateway": gateway.name})
    return project


# -- the addresses a device's files give it ---------------------------------------------------

def _loaded_files(session: Session, device: Device) -> tuple[list[ConfigVersion], bool]:
    """The files UNDM last loaded on the device, in the order loaded (the steps of its latest
    staging plan, e.g. a FortiGate's base then site file); else its latest file, not loaded
    by UNDM (False)."""
    rows = session.execute(
        select(DeploymentRecord, DeploymentTargetRecord.config_version_id)
        .join(DeploymentTargetRecord, DeploymentTargetRecord.deployment_id == DeploymentRecord.id)
        .where(DeploymentTargetRecord.device_id == device.id,
               DeploymentRecord.kind == "configuration",
               DeploymentRecord.state == "succeeded", DeploymentRecord.dry_run.is_(False),
               DeploymentTargetRecord.config_version_id.is_not(None))
        .order_by(DeploymentRecord.created_at.desc())).all()
    if rows:
        latest = rows[0][0]
        same = [(r, v) for r, v in rows if latest.staging_id and r.staging_id == latest.staging_id]
        chosen = sorted(same, key=lambda rv: rv[0].staging_step or 0) if same else [rows[0]]
        files = [session.get(ConfigVersion, v) for _, v in chosen]
        return [f for f in files if f is not None], True
    last = session.scalars(
        select(ConfigVersion).where(ConfigVersion.device_id == device.id,
                                    ConfigVersion.kind.in_(("imported", "generated")))
        .order_by(ConfigVersion.created_at.desc()).limit(1)).first()
    return ([last] if last else []), False


def network_of(address: str, prefix: int | None) -> ipaddress.IPv4Network | None:
    """The network of an address with its prefix (a /32 when unknown)."""
    return _network_of(address, prefix)


def _network_of(address: str, prefix: int | None) -> ipaddress.IPv4Network | None:
    try:
        return ipaddress.IPv4Network(f"{address}/{prefix if prefix is not None else 32}",
                                     strict=False)
    except ValueError:
        return None


def _on_bench(address: str, prefix: int | None, bench: list[str]) -> bool:
    net = _network_of(address, prefix)
    if net is None:
        return False
    for b in bench:
        try:
            if b == address or ipaddress.IPv4Address(b) in net:
                return True
        except ValueError:
            continue
    return False


@dataclass(frozen=True)
class Candidate:
    address: str
    prefix: int | None
    where: str
    line: int
    vdom: str | None
    allows: str
    file: str
    version_id: str
    on_bench: bool


def _candidates(session: Session, device: Device, registry: DriverRegistry
                ) -> tuple[list[ConfigVersion], bool, bool, list[Candidate],
                           list[dict[str, object]]]:
    driver = registry.get(device.driver_id) if device.driver_id in registry else None
    files, loaded = _loaded_files(session, device)
    bench = [d.management_address for d in device.project.devices if d.management_address]
    found_any = False
    candidates: list[Candidate] = []
    managers: list[dict[str, object]] = []
    for f in files:
        found = driver.file_addresses(f.text) if driver else None
        if found is None:
            continue
        found_any = True
        name = f.reference or f.kind
        candidates += [Candidate(a.address, a.prefix, a.where, a.line, a.vdom, a.allows, name,
                                 f.id, _on_bench(a.address, a.prefix, bench))
                       for a in found.addresses]
        managers += [{"first": m.first, "last": m.last, "text": m.text, "line": m.line,
                      "file": name} for m in found.managers]
    return files, loaded, found_any, candidates, managers


def file_candidates(session: Session, device: Device,
                    registry: DriverRegistry) -> list[Candidate]:
    """The addresses the device's files give it (offline)."""
    return _candidates(session, device, registry)[3]


def file_addresses(session: Session, device: Device, registry: DriverRegistry,
                   *, pc_address: Callable[[str], str | None] | None = None
                   ) -> dict[str, object]:
    """The addresses the device's files give it, read offline, with a suggestion for its
    network address (D-125). Nothing is sent to any device."""
    pc_address = pc_address or pc_address_towards
    files, loaded, reader, candidates, managers = _candidates(session, device, registry)
    suggested, reason = _suggest(session, device, registry, candidates)
    toward = device.network_address or suggested
    pc = pc_address(toward) if toward else None
    allowed: bool | None = None
    if pc and managers:
        here = ipaddress.IPv4Address(pc)
        allowed = any(ipaddress.IPv4Address(str(m["first"])) <= here
                      <= ipaddress.IPv4Address(str(m["last"])) for m in managers)
    return {
        "files": [{"version_id": f.id, "name": f.reference or f.kind, "loaded": loaded,
                   "created_at": f.created_at} for f in files],
        "reader": reader, "addresses": [asdict(c) for c in candidates],
        "managers": managers, "suggested": suggested, "reason": reason,
        "pc_address": pc, "pc_allowed": allowed,
        "route_hint": route_hint(device, candidates),
    }


def fill_network_addresses(session: Session, project: Project, registry: DriverRegistry,
                           actor: str) -> list[dict[str, object]]:
    """Give each device without a network address the one its files leave no doubt about
    (the suggestion of D-125), the BFW first since the others' choice can depend on its
    networks (product owner, 2026-11-30: the suggestions were right, so UNDM sets them).
    Read offline: nothing is sent to any device. Each one is audited with its file and line;
    a device whose files leave a choice keeps none, for the person to choose (D-134)."""
    gateway = default_gateway(project)
    order = sorted(project.devices,
                   key=lambda d: (gateway is None or d.id != gateway.id, d.name))
    filled: list[dict[str, object]] = []
    for d in order:
        if d.network_address or d.locked_by_deployment_id:
            continue
        candidates = _candidates(session, d, registry)[3]
        suggested, reason = _suggest(session, d, registry, candidates)
        source = next((c for c in candidates if c.address == suggested), None)
        if suggested is None or source is None:
            continue
        try:
            set_network_address(session, d, suggested, actor, source={
                "source": "file", "file": source.file, "line": source.line,
                "automatic": True, "reason": reason})
        except ConflictError:
            continue  # another device has it: left to the person
        filled.append({"device_id": d.id, "name": d.name, "address": suggested,
                       "file": source.file, "line": source.line, "reason": reason})
    return filled


def _suggest(session: Session, device: Device, registry: DriverRegistry,
             candidates: list[Candidate]) -> tuple[str | None, str]:
    """One address only when the files leave no doubt; else the person chooses."""
    off_bench = [c for c in candidates if not c.on_bench]
    unique = {c.address for c in off_bench}
    if not candidates:
        return None, "Its files give it no address UNDM can read: type it."
    if not off_bench:
        return None, "Its files give it only bench addresses: type its network address."
    with_ssh = {c.address for c in off_bench if "ssh" in c.allows.split()}
    if len(with_ssh) == 1:
        return with_ssh.pop(), "The only address outside the bench that allows SSH."
    if len(unique) == 1:
        return next(iter(unique)), "The only address its files give it outside the bench."
    gateway = default_gateway(device.project)
    if gateway is not None and gateway.id != device.id:
        nets = [n for c in _candidates(session, gateway, registry)[3]
                if not c.on_bench and (n := _network_of(c.address, c.prefix)) is not None]
        inside = {a for a in unique if any(ipaddress.IPv4Address(a) in n for n in nets)}
        if len(inside) == 1:
            return inside.pop(), f"The only one in a network of {gateway.name} (the BFW)."
    return None, f"Its files give it {len(unique)} addresses outside the bench: choose one."


def route_hint(device: Device, candidates: list[Candidate]) -> str | None:
    """A Windows route command for this PC to reach the device's network through the BFW,
    shown only (UNDM never changes this PC's network settings)."""
    gateway = default_gateway(device.project)
    if gateway is None or gateway.id == device.id or not device.network_address \
            or not gateway.network_address:
        return None
    match = next((c for c in candidates if c.address == device.network_address), None)
    net = _network_of(device.network_address, match.prefix if match else 32)
    if net is None or ipaddress.IPv4Address(gateway.network_address) in net:
        return None
    return f"route add {net.network_address} mask {net.netmask} {gateway.network_address}"
