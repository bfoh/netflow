"""This PC's Windows firewall for a file a device fetches from UNDM, read only (D-147).

A device that fetches a file sends its TFTP request (UDP 69) to this PC. Windows Defender
Firewall drops it before UNDM sees it unless an inbound rule lets it in on the profile of the
adapter it arrives on. UNDM reads, never changes: the command it shows is a suggestion for a
person with administrator rights.

Sources (Microsoft Learn, PowerShell modules NetSecurity, NetConnection, NetTCPIP and
Microsoft.PowerShell.Management, read 2026-12-02):
- ``Get-NetIPAddress -IPAddress``: the address's ``InterfaceIndex`` and ``InterfaceAlias``.
- ``Get-NetConnectionProfile -InterfaceIndex``: ``NetworkCategory`` Public, Private or
  DomainAuthenticated.
- ``Get-NetFirewallProfile -Name -PolicyStore ActiveStore``; the profile's settings are those
  of ``Set-NetFirewallProfile``: ``Enabled``; ``DefaultInboundAction`` (Block blocks inbound
  traffic that matches no inbound rule; Block is the default); ``AllowInboundRules`` (False:
  all inbound rules are ignored).
- ``Get-NetFirewallRule -PolicyStore ActiveStore -Direction Inbound -Enabled True``: the active
  store is the sum of all policy stores that apply (group policy included); ``Action`` Allow or
  Block; ``Profile`` Any, Domain, Private, Public.
- A rule's ``Get-NetFirewallApplicationFilter`` (``Program``), ``Get-NetFirewallPortFilter``
  (``Protocol``, ``LocalPort``: a port, a range, or a keyword) and
  ``Get-NetFirewallAddressFilter`` (``LocalAddress``, ``RemoteAddress``: an address, subnet,
  range or a keyword such as LocalSubnet, Intranet, Internet), each piped from the rule.
- ``New-NetFirewallRule`` (the suggestion): ``-DisplayName -Direction -Action -Protocol
  -LocalPort -Program -Profile -LocalAddress -RemoteAddress``. Its ``-OverrideBlockRules``
  ("traffic that would otherwise be blocked") is how an allow rule passes a block rule, with
  IPsec authentication: so a matching block rule wins over an ordinary allow rule.
- ``Get-Process -Id -FileVersionInfo``: ``FileName``, the file that started the process (the
  Python that runs UNDM, also when started from its virtual environment).

The script is fixed text; only validated IPv4 addresses and this process's number go into it.
It is started by its full path, without a shell or a window, with a time limit. Elsewhere
than on Windows nothing is started.
"""

from __future__ import annotations

import ipaddress
import json
import ntpath
import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

TIMEOUT_S = 120.0
NOT_HERE = "This PC's firewall is checked when UNDM runs on Windows (the bench PC)."
Outcome = Literal["allowed", "blocked", "off", "unknown", "not_here"]

_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
try {
  $out = [ordered]@{}
  $ip = Get-NetIPAddress -IPAddress '__PC__' | Select-Object -First 1
  $out.adapter = "$($ip.InterfaceAlias)"
  $cp = Get-NetConnectionProfile -InterfaceIndex $ip.InterfaceIndex | Select-Object -First 1
  $out.category = "$($cp.NetworkCategory)"
  $name = if ($out.category -eq 'DomainAuthenticated') { 'Domain' } else { $out.category }
  $out.profile = $name
  $fp = Get-NetFirewallProfile -Name $name -PolicyStore ActiveStore
  $out.enabled = "$($fp.Enabled)"
  $out.default_inbound = "$($fp.DefaultInboundAction)"
  $out.allow_inbound_rules = "$($fp.AllowInboundRules)"
  $out.program = "$((Get-Process -Id __PID__ -FileVersionInfo).FileName)"
  $rules = @()
  foreach ($r in Get-NetFirewallRule -PolicyStore ActiveStore -Direction Inbound -Enabled True) {
    $port = $r | Get-NetFirewallPortFilter
    if (@('Any', 'UDP', '17') -notcontains "$($port.Protocol)") { continue }
    $app = $r | Get-NetFirewallApplicationFilter
    $prog = [Environment]::ExpandEnvironmentVariables("$($app.Program)")
    if ("$($app.Program)" -ne 'Any' -and $prog -ne $out.program) { continue }
    $addr = $r | Get-NetFirewallAddressFilter
    $rules += [ordered]@{
      name = "$($r.DisplayName)"; action = "$($r.Action)"; profile = "$($r.Profile)";
      program = "$($app.Program)"; protocol = "$($port.Protocol)";
      local_port = @($port.LocalPort | ForEach-Object { "$_" });
      local_address = @($addr.LocalAddress | ForEach-Object { "$_" });
      remote_address = @($addr.RemoteAddress | ForEach-Object { "$_" }) }
  }
  $out.rules = $rules
  $out | ConvertTo-Json -Depth 4 -Compress
} catch {
  @{ error = "$($_.Exception.Message)" } | ConvertTo-Json -Compress
}
"""


@dataclass(frozen=True)
class FirewallCheck:
    """What this PC's firewall does with a device's request for a file (D-147)."""

    outcome: Outcome
    text: str
    command: str | None = None  # a suggestion to copy, never run by UNDM
    adapter: str = ""
    profile: str = ""
    rules: tuple[str, ...] = field(default=())  # the rules that decided, by display name


def powershell() -> str:
    root = os.environ.get("SYSTEMROOT", r"C:\Windows")
    return ntpath.join(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")


def script(pc: str, device: str, pid: int) -> str:
    """The fixed script with this check's values; only checked values go in."""
    del device  # the rules are compared with it in Python, not in the script
    return _SCRIPT.replace("__PC__", str(ipaddress.IPv4Address(pc))).replace("__PID__",
                                                                           str(int(pid)))


def _run(argv: list[str], timeout: float) -> str:
    """Start PowerShell and return what it printed (Windows only)."""
    try:
        done = subprocess.run(  # noqa: S603 - fixed program and script, no shell
            argv, capture_output=True, timeout=timeout, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return json.dumps({"error": f"no answer within {timeout:.0f} s"})
    text = (done.stdout or b"").decode("utf-8", "replace")
    if "{" not in text:
        text += json.dumps({"error": (done.stderr or b"").decode("utf-8", "replace")[-300:]
                            or "PowerShell printed nothing"})
    return text


# Replaced in tests; tests also forbid the real one (conftest).
runner: Callable[[list[str], float], str] = _run


def _within(value: str, address: ipaddress.IPv4Address) -> bool | None:
    """Whether a rule's address value covers ``address``; None for a keyword UNDM does not
    evaluate (e.g. LocalSubnet)."""
    if value.lower() == "any":
        return True
    try:
        if "-" in value:
            first, last = (ipaddress.ip_address(p.strip()) for p in value.split("-", 1))
            return (first.version == 4 and last.version == 4
                    and int(first) <= int(address) <= int(last))
        net = ipaddress.ip_network(value, strict=False)
        return net.version == 4 and address in net
    except ValueError:
        return None


def _port_covers(values: list[str], port: int) -> bool:
    for value in values:
        if value.lower() == "any":
            return True
        low, _, high = value.partition("-")
        if low.isdigit() and int(low) <= port <= int(high or low):
            return True
    return False


def _as_list(value: object, default: str = "Any") -> list[str]:
    """A value PowerShell wrote as a list, a single string or nothing."""
    if value is None or value == []:
        return [default]
    if isinstance(value, list):
        return [str(v) for v in value]
    return [str(value)]


def _matches(rule: dict[str, Any], profile: str, pc: ipaddress.IPv4Address,
             device: ipaddress.IPv4Address) -> bool | None:
    """True if the rule applies to the request, False if not, None if UNDM cannot tell."""
    profiles = {p.strip().lower() for p in str(rule.get("profile", "Any")).split(",")}
    if not ({"any", profile.lower()} & profiles):
        return False
    if str(rule.get("protocol", "Any")).lower() not in ("any", "udp", "17"):
        return False
    if not _port_covers(_as_list(rule.get("local_port")), 69):
        return False
    known = True
    for key, address in (("local_address", pc), ("remote_address", device)):
        values = _as_list(rule.get(key))
        found = [_within(v, address) for v in values]
        if True in found:
            continue
        if None in found:
            known = False
            continue
        return False
    return True if known else None


def _suggestion(program: str, profile: str, pc: str, device: str) -> str:
    return ('New-NetFirewallRule -DisplayName "UNDM file server (TFTP)" -Direction Inbound '
            f'-Action Allow -Protocol UDP -LocalPort 69 -Program "{program}" '
            f"-Profile {profile} -LocalAddress {pc} -RemoteAddress {device}")


def evaluate(data: dict[str, Any], pc: str, device: str) -> FirewallCheck:
    """The answer from what the script read."""
    if data.get("error"):
        return FirewallCheck("unknown", f"UNDM could not read this PC's firewall: "
                                        f"{str(data['error'])[:300]}")
    adapter, profile = str(data.get("adapter", "")), str(data.get("profile", ""))
    where = f"on the adapter {adapter} ({pc}, network profile {profile})"
    if str(data.get("enabled", "True")).lower() == "false":
        return FirewallCheck("off", f"This PC's firewall is off {where}: it does not drop the "
                                    "request.", adapter=adapter, profile=profile)
    default_block = str(data.get("default_inbound", "Block")).lower() != "allow"
    if str(data.get("allow_inbound_rules", "True")).lower() == "false" and default_block:
        return FirewallCheck("blocked", f"This PC's firewall ignores all inbound rules {where} "
                                        "(block all incoming connections): it drops the request.",
                             adapter=adapter, profile=profile)
    pc_ip, device_ip = ipaddress.IPv4Address(pc), ipaddress.IPv4Address(device)
    found = data.get("rules") or []
    rules = [r for r in (found if isinstance(found, list) else [found]) if isinstance(r, dict)]
    verdicts = [(r, _matches(r, profile, pc_ip, device_ip)) for r in rules]
    blocks = [r for r, m in verdicts if m is True and str(r.get("action")).lower() == "block"]
    maybe = [r for r, m in verdicts if m is None]
    allows = [r for r, m in verdicts if m is True and str(r.get("action")).lower() == "allow"]

    def names(found: list[dict[str, Any]]) -> tuple[str, ...]:
        return tuple(str(r.get("name", "?")) for r in found)

    if blocks:
        listed = ", ".join(f'"{n}"' for n in names(blocks))
        return FirewallCheck("blocked", f"This PC's firewall drops the request {where}: the block "
                                        f"rule {listed} applies, and a block rule wins over allow "
                                        "rules. See Windows Defender Firewall → Advanced settings "
                                        "→ Inbound Rules.", adapter=adapter, profile=profile,
                             rules=names(blocks))
    if maybe:
        listed = ", ".join(f'"{n}"' for n in names(maybe))
        return FirewallCheck("unknown", f"UNDM cannot tell {where}: the rule {listed} limits "
                                        "addresses by a keyword (e.g. LocalSubnet) UNDM does not "
                                        "evaluate.", adapter=adapter, profile=profile,
                             rules=names(maybe))
    if allows:
        listed = ", ".join(f'"{n}"' for n in names(allows))
        return FirewallCheck("allowed", f"This PC's firewall lets the request in {where}: rule "
                                        f"{listed}.", adapter=adapter, profile=profile,
                             rules=names(allows))
    if not default_block:
        return FirewallCheck("allowed", f"This PC's firewall lets inbound traffic in {where} "
                                        "(default inbound action Allow).", adapter=adapter,
                             profile=profile)
    program = str(data.get("program", "")) or "python.exe"
    return FirewallCheck(
        "blocked", f"This PC's firewall drops the request {where}: no inbound rule lets UDP 69 "
                   f"reach UNDM ({program}) on the {profile} profile. A person with administrator "
                   "rights can add one (PowerShell as administrator, below).",
        command=_suggestion(program, profile, pc, device), adapter=adapter, profile=profile)


def check(pc: str, device: str) -> FirewallCheck:
    """Read this PC's firewall for a request from ``device`` to ``pc`` on UDP 69."""
    try:
        text = script(pc, device, os.getpid())
        ipaddress.IPv4Address(device)
    except ValueError:
        return FirewallCheck("unknown", f"'{pc}' or '{device}' is not an IPv4 address.")
    if os.name != "nt" and runner is _run:
        return FirewallCheck("not_here", NOT_HERE)
    output = runner([powershell(), "-NoProfile", "-NonInteractive", "-Command", text],
                    TIMEOUT_S)
    try:
        data = json.loads(output[output.index("{"):])
    except ValueError:
        return FirewallCheck("unknown", "UNDM could not read this PC's firewall: PowerShell "
                                        f"answered {output.strip()[:200]!r}.")
    if not isinstance(data, dict):
        return FirewallCheck("unknown", "UNDM could not read this PC's firewall.")
    return evaluate(data, pc, device)
