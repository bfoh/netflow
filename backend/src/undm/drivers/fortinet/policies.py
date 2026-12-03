"""What a FortiOS configuration file's firewall policies say about one flow, read offline (D-147).

Used to tell whether the BFW lets a device start a file transfer (TFTP, UDP 69) towards this
PC. It reads the files UNDM holds for the BFW (base, then site), never the BFW itself, so its
answer is about those files, not the running configuration.

Sources (Fortinet Document Library, FortiOS 7.4.0, read 2026-12-02):
- CLI reference "config firewall policy": ``srcintf``, ``dstintf``, ``srcaddr``, ``dstaddr``,
  ``service`` take lists of names; ``action`` accept/deny/ipsec, default deny; ``status``
  enable/disable, default enable; ``nat`` (source NAT) enable/disable, default disable.
- "config firewall address": ``type`` ipmask (default), iprange, fqdn, geography, wildcard,
  dynamic, interface-subnet, ...; ``subnet`` (default 0.0.0.0 0.0.0.0); ``start-ip``/``end-ip``.
- "config firewall addrgrp": ``member``, ``exclude-member``; "config firewall service group":
  ``member``; "config system zone": ``interface``.
- "config firewall service custom": ``protocol`` TCP/UDP/SCTP (default), ICMP, ICMP6, IP,
  web-proxy kinds; ``protocol-number`` (0-254, default 0); ``udp-portrange``.
- Administration guide "Firewall policy": traffic that matches no policy is denied; traffic
  initiated from each direction requires its own policy.

Assumptions not found in the pages read (REFERENCE_ANALYSIS Q-67), said with each answer that
relies on them:
- the first matching policy in the file's order decides;
- a service of protocol IP with protocol number 0 (as FortiOS writes its predefined ALL) covers
  every protocol;
- ``udp-portrange`` entries are ``low[-high][:srclow[-srchigh]]``, separated by spaces.
Anything else UNDM cannot evaluate makes the answer "cannot tell", naming what it was.
"""

from __future__ import annotations

import ipaddress
import shlex
from dataclasses import dataclass, field

from undm.drivers.base import PathVerdict
from undm.drivers.fortinet.config_files import _statements

_PROTOCOLS = {"udp": 17, "tcp": 6}


@dataclass
class _Block:
    """One level of a FortiOS configuration: its settings, sub-blocks and entries (edit)."""

    sets: dict[str, list[str]] = field(default_factory=dict)
    configs: dict[str, _Block] = field(default_factory=dict)
    edits: dict[str, _Block] = field(default_factory=dict)


def _words(line: str) -> list[str]:
    try:
        return shlex.split(line, posix=True)
    except ValueError:
        return line.split()


def parse(texts: list[str]) -> _Block:
    """The files merged into one tree, in the order given (a site file adds to its base)."""
    root = _Block()
    for text in texts:
        stack: list[tuple[str, _Block]] = [("root", root)]
        for _, line in _statements(text):
            words = _words(line)
            if not words:
                continue
            verb, args = words[0], words[1:]
            top = stack[-1][1]
            if verb == "config" and args:
                stack.append(("config", top.configs.setdefault(" ".join(args), _Block())))
            elif verb == "edit" and args:
                stack.append(("edit", top.edits.setdefault(args[0], _Block())))
            elif verb == "next":
                if stack[-1][0] == "edit":
                    stack.pop()
            elif verb == "end":
                if stack[-1][0] == "edit":  # an entry left open is closed by its block's end
                    stack.pop()
                if len(stack) > 1:
                    stack.pop()
            elif verb == "set" and args:
                top.sets[args[0]] = args[1:]
            elif verb == "append" and args:
                top.sets.setdefault(args[0], []).extend(args[1:])
            elif verb == "unset" and args:
                top.sets.pop(args[0], None)
            elif verb == "delete" and args:
                top.edits.pop(args[0], None)
    return root


def _scopes(root: _Block) -> dict[str | None, _Block]:
    """The VDOMs a file configures (multi-VDOM: 'config vdom' / 'edit <name>'), else one."""
    vdoms = root.configs.get("vdom")
    if vdoms and vdoms.edits:
        return {name: block for name, block in vdoms.edits.items()}
    return {None: root}


def _interfaces(root: _Block) -> list[tuple[str, ipaddress.IPv4Network, str | None]]:
    """(interface, its network, its VDOM) from 'config system interface' 'set ip'."""
    blocks = [root.configs.get("system interface"),
              root.configs.get("global", _Block()).configs.get("system interface")]
    out = []
    for block in blocks:
        for name, entry in (block.edits.items() if block else []):
            ip = entry.sets.get("ip")
            if not ip:
                continue
            try:
                text = ip[0] if "/" in ip[0] or len(ip) < 2 else f"{ip[0]}/{ip[1]}"
                net = ipaddress.IPv4Interface(text).network
            except ValueError:
                continue
            if net.prefixlen == 0 or ip[0] == "0.0.0.0":  # noqa: S104 - "no address"
                continue
            vdom = entry.sets.get("vdom", [None])[0]
            out.append((name, net, vdom))
    return out


def _routes(scope: _Block) -> list[tuple[str, ipaddress.IPv4Network]]:
    """(interface, destination) from 'config router static' entries that name both."""
    out = []
    block = scope.configs.get("router static")
    for entry in (block.edits.values() if block else []):
        dst, device = entry.sets.get("dst"), entry.sets.get("device")
        if not dst or not device:
            continue
        try:
            text = dst[0] if "/" in dst[0] or len(dst) < 2 else f"{dst[0]}/{dst[1]}"
            out.append((device[0], ipaddress.IPv4Network(text, strict=False)))
        except ValueError:
            continue
    return out


class _Unknown(Exception):
    """Something the file says that UNDM does not evaluate."""


def _side(address: ipaddress.IPv4Address, interfaces: list[tuple[str, ipaddress.IPv4Network,
          str | None]], routes: dict[str | None, list[tuple[str, ipaddress.IPv4Network]]]
          ) -> tuple[str, str | None]:
    """The interface (and VDOM) that leads to ``address``: the most specific connected
    network or static route."""
    best: tuple[int, str, str | None] | None = None
    for name, net, vdom in interfaces:
        if address in net and (best is None or net.prefixlen > best[0]):
            best = (net.prefixlen, name, vdom)
    if best is None:
        vdom_of = {name: vdom for name, _, vdom in interfaces}
        for vdom, entries in routes.items():
            for name, net in entries:
                if address in net and (best is None or net.prefixlen > best[0]):
                    best = (net.prefixlen, name, vdom_of.get(name, vdom))
    if best is None:
        raise _Unknown(f"no interface or static route in the file leads to {address}")
    return best[1], best[2]


def _address_matches(name: str, ip: ipaddress.IPv4Address, scope: _Block,
                     seen: frozenset[str] = frozenset()) -> bool:
    if name in seen:
        raise _Unknown(f"address group '{name}' contains itself")
    addresses = scope.configs.get("firewall address", _Block()).edits
    groups = scope.configs.get("firewall addrgrp", _Block()).edits
    if name in addresses:
        entry = addresses[name]
        kind = entry.sets.get("type", ["ipmask"])[0]
        if kind == "ipmask":
            subnet = entry.sets.get("subnet", ["0.0.0.0", "0.0.0.0"])  # noqa: S104 - default
            text = subnet[0] if "/" in subnet[0] or len(subnet) < 2 else f"{subnet[0]}/{subnet[1]}"
            try:
                return ip in ipaddress.IPv4Network(text, strict=False)
            except ValueError as e:
                raise _Unknown(f"address '{name}' has a subnet UNDM cannot read") from e
        if kind == "iprange":
            try:
                first = ipaddress.IPv4Address(entry.sets.get("start-ip", ["0.0.0.0"])[0])  # noqa: S104
                last = ipaddress.IPv4Address(entry.sets.get("end-ip", ["0.0.0.0"])[0])  # noqa: S104
            except ValueError as e:
                raise _Unknown(f"address '{name}' has a range UNDM cannot read") from e
            return first <= ip <= last
        raise _Unknown(f"address '{name}' is of type {kind}")
    if name in groups:
        entry = groups[name]
        excludes = entry.sets.get("exclude", ["disable"])[0] == "enable"
        if excludes or entry.sets.get("exclude-member"):
            raise _Unknown(f"address group '{name}' excludes members")
        return any(_address_matches(m, ip, scope, seen | {name})
                   for m in entry.sets.get("member", []))
    if name == "all":
        return True
    raise _Unknown(f"address '{name}' is not defined in the file (a VIP or another object)")


def _ports(spec: str) -> list[tuple[int, int]]:
    """The destination port ranges of a 'udp-portrange' value (Q-67)."""
    out = []
    for entry in spec.split():
        dst = entry.split(":", 1)[0]
        low, _, high = dst.partition("-")
        try:
            out.append((int(low), int(high or low)))
        except ValueError as e:
            raise _Unknown(f"port range '{entry}' UNDM cannot read") from e
    return out


def _service_matches(name: str, protocol: str, port: int, scope: _Block, notes: list[str],
                     seen: frozenset[str] = frozenset()) -> bool:
    if name in seen:
        raise _Unknown(f"service group '{name}' contains itself")
    custom = scope.configs.get("firewall service custom", _Block()).edits
    groups = scope.configs.get("firewall service group", _Block()).edits
    if name in custom:
        entry = custom[name]
        kind = entry.sets.get("protocol", ["TCP/UDP/SCTP"])[0]
        if kind == "TCP/UDP/SCTP":
            spec = " ".join(entry.sets.get(f"{protocol}-portrange", []))
            return any(low <= port <= high for low, high in _ports(spec))
        if kind == "IP":
            number = int(entry.sets.get("protocol-number", ["0"])[0] or 0)
            if number == 0:
                notes.append(f"service '{name}' is protocol IP number 0, read as every protocol")
                return True
            return number == _PROTOCOLS[protocol]
        return False  # ICMP, ICMP6 and the web-proxy kinds carry no UDP
    if name in groups:
        return any(_service_matches(m, protocol, port, scope, notes, seen | {name})
                   for m in groups[name].sets.get("member", []))
    raise _Unknown(f"service '{name}' is not defined in the file (a FortiOS predefined service "
                   "UNDM does not assume)")


def _interface_matches(names: list[str], interface: str, zones: dict[str, set[str]]) -> bool:
    return any(n == "any" or n == interface or interface in zones.get(n, set()) for n in names)


def path_verdict(texts: list[str], source: str, destination: str, protocol: str = "udp",
                 port: int = 69) -> PathVerdict:
    """Whether the files' policies let ``source`` start ``protocol``/``port`` traffic to
    ``destination`` through this FortiGate."""
    what = f"{protocol.upper()} {port}" + (" (TFTP)" if (protocol, port) == ("udp", 69) else "")
    try:
        src_ip, dst_ip = ipaddress.IPv4Address(source), ipaddress.IPv4Address(destination)
    except ValueError:
        return PathVerdict("unknown", f"'{source}' or '{destination}' is not an IPv4 address")
    root = parse(texts)
    scopes = _scopes(root)
    interfaces = _interfaces(root)
    routes = {vdom: _routes(scope) for vdom, scope in scopes.items()}
    try:
        src_if, src_vdom = _side(src_ip, interfaces, routes)
        dst_if, dst_vdom = _side(dst_ip, interfaces, routes)
    except _Unknown as e:
        return PathVerdict("unknown", f"UNDM cannot tell: {e}.")
    if src_if == dst_if:
        return PathVerdict("unknown", f"{source} and {destination} are both behind {src_if}: "
                                      "the traffic may not pass through the FortiGate.")
    if src_vdom != dst_vdom:
        return PathVerdict("unknown", f"{src_if} and {dst_if} are in different VDOMs: UNDM does "
                                      "not evaluate traffic between VDOMs.")
    scope = scopes.get(src_vdom) or scopes.get(None)
    if scope is None:
        return PathVerdict("unknown", f"the file configures no VDOM '{src_vdom}'.")
    zones = {name: set(entry.sets.get("interface", []))
             for name, entry in scope.configs.get("system zone", _Block()).edits.items()}
    way = f"{src_if} → {dst_if}"
    policies = scope.configs.get("firewall policy", _Block()).edits
    notes: list[str] = ["the first matching policy in the file's order decides"]
    for pid, policy in policies.items():
        s = policy.sets
        if s.get("status", ["enable"])[0] == "disable":
            continue
        label = f"policy {pid}" + (f" \"{s['name'][0]}\"" if s.get("name") else "")
        try:
            if not (_interface_matches(s.get("srcintf", []), src_if, zones)
                    and _interface_matches(s.get("dstintf", []), dst_if, zones)):
                continue
            for negate in ("srcaddr-negate", "dstaddr-negate", "service-negate"):
                if s.get(negate, ["disable"])[0] == "enable":
                    raise _Unknown(f"it uses {negate}")
            if s.get("internet-service", ["disable"])[0] == "enable":
                raise _Unknown("it matches Internet services")
            if s.get("users") or s.get("groups") or s.get("fsso-groups"):
                raise _Unknown("it matches users or groups")
            if not any(_address_matches(a, src_ip, scope) for a in s.get("srcaddr", [])):
                continue
            if not any(_address_matches(a, dst_ip, scope) for a in s.get("dstaddr", [])):
                continue
            if not any(_service_matches(v, protocol, port, scope, notes)
                       for v in s.get("service", [])):
                continue
        except _Unknown as e:
            return PathVerdict("unknown", f"{label} ({way}) may match first, and UNDM cannot "
                                          f"tell: {e}.", policy=pid, notes=tuple(notes))
        action = s.get("action", ["deny"])[0]
        schedule = s.get("schedule", ["always"])[0]
        if schedule != "always":
            notes.append(f"{label} applies only on schedule '{schedule}'")
        if action == "accept":
            nat = s.get("nat", ["disable"])[0] == "enable"
            text = f"{label} lets {way} through for {what}."
            if nat:
                text += (" It translates the source address (nat enable), so the request "
                         "reaches this PC from the FortiGate's address and UNDM refuses it as "
                         "coming from another address.")
            return PathVerdict("allowed", text, policy=pid, translated=nat, notes=tuple(notes))
        if action == "deny":
            return PathVerdict("denied", f"{label} denies {way} for {what}.", policy=pid,
                               notes=tuple(notes))
        return PathVerdict("unknown", f"{label} ({way}) has action {action}: UNDM cannot tell.",
                           policy=pid, notes=tuple(notes))
    return PathVerdict("denied", f"no policy lets {way} through for {what}; FortiOS denies "
                                 "traffic no policy matches. The device starts the transfer, so "
                                 f"a policy is needed in this direction ({way}).",
                       notes=tuple(notes))


def capture_hint(source: str, port: int) -> str:
    """What a person can run in the FortiGate's CLI, while a device asks for a file, to see
    where its request stops (D-148). Syntax from the FortiOS 7.4.0 administration guide,
    "Performing a sniffer trace or packet capture": ``diagnose sniffer packet <interface>
    <'filter'> <verbose> <count> <tsformat>``, interface ``any``, the filter in single quotes,
    verbose 4 = packet headers with the interface name, ``l`` = local time. The filter's own
    form (``host … and port …``) is the common tcpdump form, not confirmed there (Q-71)."""
    return f"diagnose sniffer packet any 'host {source} and port {port}' 4 20 l"

