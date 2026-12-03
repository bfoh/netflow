"""Simulated drivers for the three initial target families.

IMPORTANT: the capability profiles below describe *simulations*. They are
chosen to exercise different orchestration paths (e.g. one profile without
configuration rollback) and are NOT claims about what the real products or a
specific firmware release support. Real adapters declare capabilities only
after verification against vendor documentation and lab equipment.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from pathlib import Path
from typing import ClassVar

from undm.domain.operations import DeviceOperation
from undm.drivers.aruba.config_files import RELOAD_NOTES as AOS_SWITCH_RELOAD_NOTES
from undm.drivers.aruba.config_files import file_addresses as aos_switch_file_addresses
from undm.drivers.aruba.config_files import inspect_aos_switch_file
from undm.drivers.base import (
    ApplyMode,
    Capability,
    ConfigFileReport,
    ConfigurationBackup,
    Credentials,
    DeviceDriver,
    DeviceFacts,
    DriverInfo,
    FileAddresses,
    FirmwareImageRef,
    OperationResult,
    PathVerdict,
)
from undm.drivers.blackbox.config_files import RELOAD_NOTES as BLACKBOX_RELOAD_NOTES
from undm.drivers.blackbox.config_files import blackbox_file_addresses, inspect_blackbox_config
from undm.drivers.fortinet.config_files import RELOAD_NETWORK_NOTE as FORTIOS_RELOAD_NETWORK_NOTE
from undm.drivers.fortinet.config_files import RELOAD_NOTES as FORTIOS_RELOAD_NOTES
from undm.drivers.fortinet.config_files import file_addresses as fortios_file_addresses
from undm.drivers.fortinet.config_files import (
    insert_secret_values,
    inspect_fortios_file,
    is_secret_setting,
)
from undm.drivers.fortinet.policies import capture_hint as fortios_capture_hint
from undm.drivers.fortinet.policies import path_verdict as fortios_path_verdict
from undm.drivers.mock.lab import SimulatedDevice, default_lab
from undm.drivers.nokia.flexi import RELOAD_NOTES as FLEXI_RELOAD_NOTES
from undm.drivers.nokia.sar_files import RELOAD_NETWORK_NOTE as SAR_RELOAD_NETWORK_NOTE
from undm.drivers.nokia.sar_files import RELOAD_NOTES as SAR_RELOAD_NOTES
from undm.drivers.nokia.sar_files import file_addresses as sar_file_addresses
from undm.drivers.nokia.sar_files import is_sros_configuration

Op = DeviceOperation
C = Capability


def _lines(text: str) -> list[str]:
    return [ln.rstrip() for ln in text.splitlines() if ln.strip()]


class MockDriver(DeviceDriver):
    model: ClassVar[str] = "SIM"
    initial_os_version: ClassVar[str] = "0.0.0"

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self._dev: SimulatedDevice | None = None

    # -- helpers ------------------------------------------------------------------
    def _device(self, op: DeviceOperation) -> SimulatedDevice | OperationResult:
        if self._dev is None:
            return OperationResult.failed(op, "Not connected")
        if not self._dev.reachable:
            return OperationResult.failed(op, f"{self.target.management_address} unreachable")
        if op in self._dev.fail_on:
            return OperationResult.failed(op, f"Simulated failure injected for {op.value}")
        return self._dev

    def _require(self, op: DeviceOperation) -> OperationResult | None:
        missing = self.missing_capabilities(op)
        return self._unsupported(op) if missing else None

    # -- session --------------------------------------------------------------------
    def connect(self) -> OperationResult:
        op = Op.CHECK_REACHABILITY
        dev = default_lab().get_or_create(
            self.target.management_address, self.info.vendor, self.model,
            self.initial_os_version, device_id=self.target.device_id,
        )
        if dev is None:
            return OperationResult.failed(op, "No simulated device at this address")
        if not dev.reachable:
            return OperationResult.failed(op, f"{dev.address} unreachable (simulated)")
        if C.FIRMWARE_SECONDARY_IMAGE in self.capabilities() and dev.secondary_firmware is None:
            dev.secondary_firmware = self.initial_os_version  # shipped with the same image
        self._dev = dev
        return OperationResult.success(op, message="connected (simulated)")

    def disconnect(self) -> None:
        self._dev = None

    # -- read-only ------------------------------------------------------------------
    def get_device_facts(self) -> OperationResult:
        dev = self._device(Op.GET_FACTS)
        if isinstance(dev, OperationResult):
            return dev
        facts = DeviceFacts(
            hostname=dev.hostname,
            vendor=dev.vendor,
            model=dev.model,
            os_version=dev.os_version,
            serial_number=dev.serial_number,
            extra={"factory_default": dev.factory_default, "simulated": True},
        )
        return OperationResult.success(Op.GET_FACTS, facts)

    def get_running_configuration(self) -> OperationResult:
        dev = self._device(Op.GET_RUNNING_CONFIGURATION)
        if isinstance(dev, OperationResult):
            return dev
        return OperationResult.success(Op.GET_RUNNING_CONFIGURATION, dev.running_config)

    def backup_configuration(self) -> OperationResult:
        op = Op.BACKUP_CONFIGURATION
        if r := self._require(op):
            return r
        dev = self._device(op)
        if isinstance(dev, OperationResult):
            return dev
        ref = "ckpt-" + hashlib.sha256(dev.running_config.encode()).hexdigest()[:12]
        dev.checkpoints[ref] = dev.running_config
        return OperationResult.success(
            op, ConfigurationBackup(self.target.device_id, dev.running_config, ref)
        )

    def get_firmware_information(self) -> OperationResult:
        dev = self._device(Op.GET_FIRMWARE_INFORMATION)
        if isinstance(dev, OperationResult):
            return dev
        return OperationResult.success(
            Op.GET_FIRMWARE_INFORMATION,
            {"running": dev.os_version, "staged": dev.staged_firmware,
             "previous": dev.previous_os_version, "secondary": dev.secondary_firmware},
        )

    # -- impacting ------------------------------------------------------------------
    def apply_configuration(self, config: str, mode: ApplyMode) -> OperationResult:
        op = Op.APPLY_CONFIGURATION
        if r := self._require(op):
            return r
        if mode is ApplyMode.REPLACE and C.CONFIGURATION_REPLACE not in self.capabilities():
            return OperationResult.unsupported(op, "Replace mode is not supported by this driver")
        dev = self._device(op)
        if isinstance(dev, OperationResult):
            return dev
        new_lines = [ln for ln in _lines(config) if ln.strip() not in dev.ignored_lines]
        if mode is ApplyMode.REPLACE:
            dev.running_config = "\n".join(new_lines) + "\n"
        else:
            existing = _lines(dev.running_config)
            merged = existing + [ln for ln in new_lines if ln not in existing]
            dev.running_config = "\n".join(merged) + "\n"
        for ln in new_lines:
            if ln.startswith("hostname "):
                dev.hostname = ln.split(None, 1)[1].strip()
        dev.factory_default = False
        return OperationResult.success(op, message=f"applied ({mode.value}, simulated)")

    def save_configuration(self) -> OperationResult:
        dev = self._device(Op.SAVE_CONFIGURATION)
        if isinstance(dev, OperationResult):
            return dev
        dev.startup_config = dev.running_config
        return OperationResult.success(Op.SAVE_CONFIGURATION)

    def rollback_configuration(self, backup: ConfigurationBackup) -> OperationResult:
        op = Op.ROLLBACK_CONFIGURATION
        if r := self._require(op):
            return r
        dev = self._device(op)
        if isinstance(dev, OperationResult):
            return dev
        if backup.reference not in dev.checkpoints:
            return OperationResult.failed(op, f"Checkpoint {backup.reference} not found on device")
        dev.running_config = dev.checkpoints[backup.reference]
        return OperationResult.success(op, message=f"rolled back to {backup.reference}")

    def stage_firmware(self, image: FirmwareImageRef) -> OperationResult:
        op = Op.STAGE_FIRMWARE
        if r := self._require(op):
            return r
        dev = self._device(op)
        if isinstance(dev, OperationResult):
            return dev
        dev.staged_firmware = image.version
        return OperationResult.success(op, {"staged": image.version, "sha256": image.sha256})

    def stage_firmware_secondary(self, image: FirmwareImageRef) -> OperationResult:
        op = Op.STAGE_FIRMWARE_SECONDARY
        if r := self._require(op):
            return r
        dev = self._device(op)
        if isinstance(dev, OperationResult):
            return dev
        dev.secondary_firmware = image.version
        return OperationResult.success(
            op, {"secondary": image.version},
            f"{image.version} is in the secondary image slot (simulated)")

    def install_firmware(self) -> OperationResult:
        op = Op.INSTALL_FIRMWARE
        if r := self._require(op):
            return r
        dev = self._device(op)
        if isinstance(dev, OperationResult):
            return dev
        if not dev.staged_firmware:
            return OperationResult.failed(op, "No firmware image staged")
        dev.previous_os_version, dev.os_version = dev.os_version, dev.staged_firmware
        dev.staged_firmware = None
        return OperationResult.success(op, {"running": dev.os_version})

    def rollback_firmware(self) -> OperationResult:
        op = Op.ROLLBACK_FIRMWARE
        if r := self._require(op):
            return r
        dev = self._device(op)
        if isinstance(dev, OperationResult):
            return dev
        if not dev.previous_os_version:
            return OperationResult.failed(op, "No previous firmware recorded")
        dev.os_version, dev.previous_os_version = dev.previous_os_version, None
        return OperationResult.success(op, {"running": dev.os_version})

    def reboot(self) -> OperationResult:
        op = Op.REBOOT
        if r := self._require(op):
            return r
        dev = self._device(op)
        if isinstance(dev, OperationResult):
            return dev
        dev.running_config = dev.startup_config
        if dev.unreachable_after_reboot:
            dev.reachable = False  # simulates a device that does not come back
        self._dev = None  # a reboot drops the session; callers must reconnect
        return OperationResult.success(op, message="rebooted (simulated)")

    restart_command = "(simulated restart)"

    def restart(self) -> OperationResult:
        return self.reboot()

    def provision_factory_default_device(self, bootstrap_config: str) -> OperationResult:
        op = Op.PROVISION_FACTORY_DEFAULT
        if r := self._require(op):
            return r
        dev = self._device(op)
        if isinstance(dev, OperationResult):
            return dev
        if not dev.factory_default:
            return OperationResult.failed(op, "Device is not in factory-default state")
        result = self.apply_configuration(bootstrap_config, ApplyMode.MERGE)
        if not result.ok:
            return result
        dev.startup_config = dev.running_config
        return OperationResult.success(op, message="bootstrapped (simulated)")

    # -- troubleshooting: answered for the units of the simulated lab (SYNTHETIC) --------
    def ping(self, target: str, count: int = 4,
             context: Mapping[str, str] | None = None) -> OperationResult:
        op = Op.PING
        if r := self._require(op):
            return r
        dev = self._device(op)
        if isinstance(dev, OperationResult):
            return dev
        unit = default_lab().get(target)
        received = count if unit is not None and unit.reachable else 0
        return OperationResult.success(op, {
            "sent": count, "received": received, "rtt_ms": [1.0] * received,
            "raw": f"(simulated) {received} of {count} replies from {target}"})

    def traceroute(self, target: str,
                   context: Mapping[str, str] | None = None) -> OperationResult:
        op = Op.TRACEROUTE
        if r := self._require(op):
            return r
        dev = self._device(op)
        if isinstance(dev, OperationResult):
            return dev
        unit = default_lab().get(target)
        hop = ({"n": 1, "address": target, "rtt_ms": [1.0, 1.0, 1.0]}
               if unit is not None and unit.reachable
               else {"n": 1, "address": None, "rtt_ms": [None, None, None]})
        return OperationResult.success(op, {"hops": [hop],
                                            "raw": f"(simulated) traceroute to {target}"})


_COMMON = frozenset(
    {C.SSH, C.CONFIGURATION_BACKUP, C.CONFIGURATION_APPLY, C.FIRMWARE_UPGRADE, C.REBOOT,
     C.RESTART, C.PING, C.TRACEROUTE}
)


class MockFortiGateDriver(MockDriver):
    reload_notes = FORTIOS_RELOAD_NOTES
    reload_network_note = FORTIOS_RELOAD_NETWORK_NOTE
    model = "SIM-FGT"
    initial_os_version = "sim-7.0.0"
    info = DriverInfo(
        driver_id="mock.fortinet.fortios",
        vendor="Fortinet",
        platform="fortios",
        os_family="FortiOS",
        description="Simulated FortiGate (no rollback capability in this simulation profile)",
        simulated=True,
        # Restoring a base file (full backup) is simulated too, so a staging run can be
        # practised end to end (D-085); it says nothing about real units.
        capabilities=_COMMON | {C.REST_API, C.ZERO_TOUCH_PROVISIONING, C.CONFIGURATION_REPLACE,
                                C.LICENSE_FILE},
    )

    license_command = "(simulated license load)"

    def load_license(self, path: Path, name: str) -> OperationResult:
        op = Op.APPLY_CONFIGURATION
        if r := self._require(op):
            return r
        if not path.read_bytes():
            return OperationResult.failed(op, "The license file is empty")
        r = self.reboot()
        return OperationResult.success(op, {"restarting": True},
                                       f"license '{name}' loaded and the unit restarted "
                                       "(simulated)") if r.ok else r

    @classmethod
    def inspect_config_file(cls, text: str) -> ConfigFileReport | None:
        return inspect_fortios_file(text)

    @classmethod
    def file_addresses(cls, text: str) -> FileAddresses | None:
        return fortios_file_addresses(text)

    @classmethod
    def file_path_verdict(cls, texts: list[str], source: str, destination: str,
                          protocol: str = "udp", port: int = 69) -> PathVerdict | None:
        return fortios_path_verdict(texts, source, destination, protocol, port)

    @classmethod
    def capture_hint(cls, source: str, port: int) -> str | None:
        return fortios_capture_hint(source, port)

    def prepare_for_device(self, config: str, secrets: Mapping[str, str]) -> str:
        # Checked like a real unit, but the simulation never holds the value: it keeps an
        # encrypted-looking placeholder, as a FortiGate displays secrets.
        return insert_secret_values(config, secrets, mask="<simulated>")

    def expected_lines(self, config: str) -> list[str]:
        return [ln for ln in super().expected_lines(config) if not is_secret_setting(ln)]


class MockBlackBoxSwitchDriver(MockDriver):
    reload_notes = BLACKBOX_RELOAD_NOTES
    secondary_check_note = "Check 'show version' (Active and Alternate Image) on the switch"
    model = "SIM-BB"
    initial_os_version = "sim-00.01.00"
    info = DriverInfo(
        driver_id="mock.blackbox.switch",
        vendor="Black Box",
        platform="blackbox",
        os_family="Black Box managed switch",
        description="Simulated Black Box managed switch (proves the workflow only)",
        simulated=True,
        capabilities=_COMMON | {C.CONFIGURATION_REPLACE},
    )

    @classmethod
    def inspect_config_file(cls, text: str) -> ConfigFileReport | None:
        return inspect_blackbox_config(text)

    @classmethod
    def file_addresses(cls, text: str) -> FileAddresses | None:
        return blackbox_file_addresses(text)


class MockArubaAOSCXDriver(MockDriver):
    model = "SIM-CX"
    initial_os_version = "sim-10.0.0"
    info = DriverInfo(
        driver_id="mock.aruba.aoscx",
        vendor="Aruba",
        platform="aoscx",
        os_family="AOS-CX",
        description="Simulated AOS-CX switch",
        simulated=True,
        capabilities=_COMMON
        | {C.REST_API, C.CONFIGURATION_ROLLBACK, C.CONFIGURATION_REPLACE,
           C.FIRMWARE_ROLLBACK, C.ZERO_TOUCH_PROVISIONING},
    )


class MockCiscoIOSXEDriver(MockDriver):
    model = "SIM-IOSXE"
    initial_os_version = "sim-17.0.0"
    info = DriverInfo(
        driver_id="mock.cisco.iosxe",
        vendor="Cisco",
        platform="iosxe",
        os_family="IOS-XE",
        description="Simulated IOS-XE router/switch",
        simulated=True,
        capabilities=_COMMON
        | {C.NETCONF, C.CONFIGURATION_ROLLBACK, C.CONFIGURATION_REPLACE, C.SERIAL_CONSOLE},
    )


class MockArubaOSSwitchDriver(MockDriver):
    reload_notes = AOS_SWITCH_RELOAD_NOTES
    secondary_check_note = "Check 'show flash' before restarting it from secondary"
    model = "SIM-2930F"
    initial_os_version = "WC.16.10.0010"
    info = DriverInfo(
        driver_id="mock.aruba.aos_switch",
        vendor="Aruba",
        platform="aos_switch",
        os_family="ArubaOS-Switch",
        description="Simulated ArubaOS-Switch (e.g. 2930F); dual image banks simulated as "
                    "firmware rollback, no configuration rollback",
        simulated=True,
        capabilities=_COMMON | {C.FIRMWARE_ROLLBACK, C.CONFIGURATION_REPLACE,
                                C.FIRMWARE_SECONDARY_IMAGE},
    )

    @classmethod
    def inspect_config_file(cls, text: str) -> ConfigFileReport | None:
        return inspect_aos_switch_file(text)

    @classmethod
    def file_addresses(cls, text: str) -> FileAddresses | None:
        return aos_switch_file_addresses(text)


class MockNokiaSarDriver(MockDriver):
    reload_notes = SAR_RELOAD_NOTES
    reload_network_note = SAR_RELOAD_NETWORK_NOTE
    model = "SIM-SAR-Hmc"
    initial_os_version = "sim-20.5.R1"
    info = DriverInfo(
        driver_id="mock.nokia.sar",
        vendor="Nokia",
        platform="sros_sar",
        os_family="SR OS (7705 SAR)",
        description="Simulated Nokia 7705 SAR-Hmc (proves the workflow only); its first "
                    "access runs on the simulated console",
        simulated=True,
        capabilities=frozenset({C.SERIAL_CONSOLE, C.CONFIGURATION_BACKUP,
                                C.CONFIGURATION_APPLY, C.PING}),
    )

    @classmethod
    def file_addresses(cls, text: str) -> FileAddresses | None:
        return sar_file_addresses(text) if is_sros_configuration(text) else None


class MockNokiaFlexiDriver(MockDriver):
    reload_notes = FLEXI_RELOAD_NOTES
    model = "SIM-FSMF"
    initial_os_version = "sim-SBTS"
    info = DriverInfo(
        driver_id="mock.nokia.flexi",
        vendor="Nokia",
        platform="flexi_sbts",
        os_family="SBTS (Flexi Multiradio 10)",
        description="Simulated Nokia Flexi BBU (FSMF) for practising the guided steps; the "
                    "steps are done by a person in the real portal",
        simulated=True,
        capabilities=frozenset({C.GUIDED_STAGING, C.SERVICE_DISCOVERY}),
    )
    guided_procedure = "flexi_bbu"

    # SYNTHETIC answers for practising the reading (D-130): they say nothing about what a
    # real FSMF offers. Nothing is sent anywhere.
    def discover_services(self) -> OperationResult:
        return OperationResult.success(DeviceOperation.DISCOVER_SERVICES, {
            "address": self.target.management_address, "simulated": True, "ports": [
                {"port": 22, "kind": "ssh", "name": "SSH", "reference": "RFC 4253",
                 "open": False, "banner": None, "certificate": None,
                 "note": "Simulated: nothing was sent."},
                {"port": 443, "kind": "https", "name": "HTTPS (web portal)",
                 "reference": "RFC 8446", "open": True, "banner": None,
                 "certificate": {"subject": "CN=SIMULATED", "issuer": "CN=SIMULATED",
                                 "not_after": "2099-01-01T00:00:00+00:00", "sha256": "0" * 64,
                                 "tls": "SIMULATED"},
                 "note": "Simulated: nothing was sent."},
                {"port": 830, "kind": "netconf", "name": "NETCONF over SSH",
                 "reference": "RFC 6242", "open": True, "banner": "SSH-2.0-SIMULATED",
                 "certificate": None, "note": "Simulated: nothing was sent."},
            ]}, message="Simulated: 2 of 3 management ports answer")

    def netconf_hello(self, credentials: Credentials) -> OperationResult:
        return OperationResult.success(DeviceOperation.NETCONF_HELLO, {
            "session_id": "1", "simulated": True, "base_versions": ["1.0", "1.1"],
            "capabilities": ["urn:ietf:params:netconf:base:1.0",
                             "urn:ietf:params:netconf:base:1.1",
                             "urn:example:simulated:software?module=simulated-software"
                             "&revision=2026-01-01"],
            "modules": [{"name": "simulated-software", "namespace":
                         "urn:example:simulated:software", "revision": "2026-01-01"}],
            "host_key": "SIMULATED", "note": "Simulated: nothing was sent."},
            message="Simulated: it announces 3 capabilities and 1 YANG module")


MOCK_DRIVERS: tuple[type[MockDriver], ...] = (
    MockArubaOSSwitchDriver,
    MockFortiGateDriver,
    MockBlackBoxSwitchDriver,
    MockNokiaSarDriver,
    MockNokiaFlexiDriver,
    MockArubaAOSCXDriver,
    MockCiscoIOSXEDriver,
)
