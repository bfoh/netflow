"""Why a device's request for a file may not reach UNDM, read only (D-147).

At its network address a device fetches its file through the BFW (D-135). Its request can be
dropped by the BFW (no policy lets the device's network start traffic to this PC on UDP 69, or
one that translates its address, Q-62) or by this PC's firewall on the adapter towards the
BFW. UNDM reads both: this PC's firewall (``pc_firewall``) and the policies in the files it
holds for the BFW (the BFW's driver, offline). Nothing is sent to the BFW or the device, and
nothing on this PC is changed.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from undm.db.models import ConfigVersion, Device
from undm.drivers.base import ApplyMode
from undm.drivers.registry import DriverRegistry
from undm.services import pc_firewall, reach

PROTOCOL, PORT = "udp", 69


def _pc(device: Device, registry: DriverRegistry, address: str,
        pc_address: str | None) -> dict[str, Any]:
    if reach.is_simulated(device, registry):
        return {"outcome": "simulated",
                "text": "Simulated device: this PC's firewall is not checked."}
    if pc_address is None:
        return {"outcome": "unknown", "text": f"This PC has no route to {address}."}
    found = pc_firewall.check(pc_address, address)
    return {**asdict(found), "rules": list(found.rules)}


def _bfw_files(session: Session, gateway: Device,
               registry: DriverRegistry) -> tuple[list[ConfigVersion], bool]:
    """The BFW's files to read: those UNDM loaded on it (its latest staging plan); else its
    newest complete file and its newest site file together (D-148): a site file alone lacks the
    services and objects its base file defines."""
    files, loaded = reach._loaded_files(session, gateway)
    if loaded or gateway.driver_id not in registry:
        return files, loaded
    driver = registry.get(gateway.driver_id)
    recent = session.scalars(
        select(ConfigVersion).where(ConfigVersion.device_id == gateway.id,
                                    ConfigVersion.kind.in_(("imported", "generated")))
        .order_by(ConfigVersion.created_at.desc()).limit(20)).all()
    base: ConfigVersion | None = None
    site: ConfigVersion | None = None
    for version in recent:
        report = driver.inspect_config_file(version.text)
        mode = report.apply_mode if report else None
        if mode is ApplyMode.REPLACE and base is None:
            base = version
        elif mode is ApplyMode.MERGE and site is None:
            site = version
    chosen = [v for v in (base, site) if v is not None]
    return (chosen or files), False


def _bfw(session: Session, device: Device, registry: DriverRegistry, address: str,
         pc_address: str | None) -> dict[str, Any]:
    gateway = reach.default_gateway(device.project) if device.project else None
    if gateway is None:
        return {"outcome": "unknown",
                "text": "Choose the system's BFW first (In the network tab, BFW)."}
    if gateway.id == device.id:
        return {"outcome": "unknown", "text": f"{device.name} is the BFW: its own files do not "
                                              "say what reaches it from its networks."}
    if pc_address is None:
        return {"outcome": "unknown", "text": f"This PC has no route to {address}."}
    files, loaded = _bfw_files(session, gateway, registry)
    if not files:
        return {"outcome": "unknown", "device": gateway.name,
                "text": f"UNDM holds no file for {gateway.name}: import its files to check "
                        "its policies."}
    names = [f.reference or f.kind for f in files]
    driver = registry.get(gateway.driver_id) if gateway.driver_id in registry else None
    verdict = driver.file_path_verdict([f.text for f in files], address, pc_address,
                                       PROTOCOL, PORT) if driver else None
    if verdict is None:
        return {"outcome": "unknown", "device": gateway.name, "files": names,
                "text": f"UNDM cannot read {gateway.name}'s policies from its files."}
    which = ", ".join(names)
    source = f"In {gateway.name}'s file{'s' if len(names) > 1 else ''} {which} " \
             f"({'the ones UNDM loaded' if loaded else 'not loaded by UNDM'}; not its running " \
             "configuration)"
    return {"outcome": verdict.outcome, "text": f"{source}: {verdict.text}",
            "policy": verdict.policy, "translated": verdict.translated,
            "notes": list(verdict.notes), "device": gateway.name, "files": names}


def check(session: Session, device: Device, registry: DriverRegistry) -> dict[str, Any]:
    """Both checks for a request from the device's network address to this PC (UDP 69)."""
    address = device.network_address
    if not address:
        problem = (f"{device.name} has no network address: at its bench address this PC and "
                   "the device are on one cable.")
        return {"device": device.name, "address": None, "pc_address": None,
                "pc": {"outcome": "unknown", "text": problem},
                "bfw": {"outcome": "unknown", "text": problem}}
    pc_address = reach.pc_address_towards(address)
    result: dict[str, Any] = {
        "device": device.name, "address": address, "pc_address": pc_address,
        "pc": _pc(device, registry, address, pc_address),
        "bfw": _bfw(session, device, registry, address, pc_address)}
    result["summary"] = _none_found(result, device, registry)
    return result


def _none_found(result: dict[str, Any], device: Device, registry: DriverRegistry) -> str | None:
    """When neither check shows what drops the request: what else it can be, and how to see
    where it stops on the BFW, if its driver documents a way (D-148)."""
    pc, bfw = result["pc"], result["bfw"]
    if pc["outcome"] not in ("allowed", "off", "unknown", "simulated"):
        return None
    if bfw["outcome"] not in ("allowed", "unknown") or bfw.get("translated"):
        return None
    gateway = reach.default_gateway(device.project) if device.project else None
    text = ("Neither check shows what drops the request. The BFW's running policies may differ "
            "from its files, or the device may not send the request through the BFW (its "
            "gateway or route).")
    driver = registry.get(gateway.driver_id) \
        if gateway is not None and gateway.driver_id in registry else None
    hint = driver.capture_hint(str(result["address"]), PORT) if driver else None
    if gateway is not None and hint:
        text += (f" To see where it stops, run this in {gateway.name}'s SSH window while a plan "
                 f"waits for the file: {hint}. No line: the request does not reach the BFW. "
                 "Lines on the device's side only: the BFW drops it. A line towards this PC: it "
                 "is dropped after the BFW or on this PC. (Syntax from the vendor's guide; the "
                 "filter's form is UNDM's assumption, Q-71.)")
    return text


def event_lines(result: dict[str, Any]) -> list[tuple[str, str]]:
    """(status, message) for a plan's events: one for this PC, one for the BFW's files."""
    out = []
    pc, bfw = result["pc"], result["bfw"]
    text = f"Checked this PC: {pc['text']}"
    if pc.get("command"):
        text += f" Command to copy (PowerShell as administrator): {pc['command']}"
    out.append(("ok" if pc["outcome"] in ("allowed", "off") else "warning", text))
    text = f"Checked the BFW's files: {bfw['text']}"
    if bfw.get("notes"):
        text += " (UNDM assumes: " + "; ".join(bfw["notes"]) + ".)"
    out.append(("ok" if bfw["outcome"] == "allowed" and not bfw.get("translated") else
                "warning", text))
    if result.get("summary"):
        out.append(("warning", f"Checked both: {result['summary']}"))
    return out
