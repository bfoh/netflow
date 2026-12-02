"""Firmware upgrade orchestration (same lifecycle and safety rules as configuration).

Per device: preflight (reachability, identity, current version) -> configuration
backup -> stage image -> install -> reboot -> wait until reachable -> verify the
running version equals the target. A plan may also write the image into the secondary
image slot: only once the device runs the target from its primary slot, so a failed new
image never leaves both slots without the previous release. Devices are upgraded one
at a time and the run stops at the first failure (failure containment). Recovery uses firmware
rollback only where the driver declares it; otherwise the device is reported as
needing manual (possibly console/physical) recovery.

Firmware deployments always need: an approved image with verified integrity
(checked by the service) or, by product owner decision D-062, an image approved with a
written reason for the missing vendor checksum (reported as a warning in the plan), a
maintenance window, and an approver who is not the creator.
"""

from __future__ import annotations

from datetime import UTC, datetime

from undm.domain.lifecycle import DeploymentState
from undm.domain.operations import DeviceOperation
from undm.domain.versions import compare
from undm.drivers.base import DeviceDriver, OperationResult, ResultStatus
from undm.orchestration.deployment import (
    ApprovalRequiredError,
    Deployment,
    DeploymentOrchestrator,
    DeploymentTarget,
    EventSink,
    TargetState,
)

S = DeploymentState
MAX_WINDOW_HOURS = 24


#: What else to check when a device at its network address did not fetch a file (D-146).
NETWORK_FETCH_HINT = (
    "At its network address the device fetches the file through the BFW: the BFW must let it "
    "reach this PC on UDP port 69 (TFTP), and this PC's firewall must allow that on the adapter "
    "towards the BFW. Or make the plan again with Where it runs: Bench address only.")


class FirmwareOrchestrator(DeploymentOrchestrator):
    def __init__(self, sink: EventSink | None = None, *, reboot_wait_attempts: int = 30,
                 reboot_wait_delay_s: float = 20.0,
                 require_separate_approver: bool = True) -> None:
        # A second approver is the default; a bench policy may relax it explicitly.
        super().__init__(sink, require_separate_approver=require_separate_approver,
                         restart_wait_attempts=reboot_wait_attempts,
                         restart_wait_delay_s=reboot_wait_delay_s)

    # -- validate + preview -----------------------------------------------------------
    def _validate(self, dep: Deployment) -> bool:
        problems: list[tuple[str, DeploymentTarget | None]] = []
        if dep.firmware is None:
            problems.append(("no firmware image selected", None))
        if not dep.targets:
            problems.append(("deployment has no targets", None))
        seen: set[str] = set()
        for t in dep.targets:
            if t.device_id in seen:
                problems.append((f"device {t.device_name} listed twice", t))
            seen.add(t.device_id)
            missing = (t.driver.missing_capabilities(DeviceOperation.INSTALL_FIRMWARE)
                       | t.driver.missing_capabilities(DeviceOperation.REBOOT)
                       | t.driver.missing_capabilities(DeviceOperation.BACKUP_CONFIGURATION))
            if missing:
                problems.append((
                    "driver cannot perform firmware upgrades "
                    f"(lacks {', '.join(sorted(m.value for m in missing))})", t))
            elif dep.also_secondary and t.driver.missing_capabilities(
                    DeviceOperation.STAGE_FIRMWARE_SECONDARY):
                problems.append((
                    "the plan also writes the secondary image, but this driver has no "
                    "secondary image slot procedure", t))
        for message, target in problems:
            if target is not None:
                target.message = message
            self._emit(dep, "validate", "error", message, target)
        if not problems:
            self._emit(dep, "validate", "ok", f"{len(dep.targets)} target(s) valid")
        return not problems

    def _version_problem(self, dep: Deployment, current: str) -> str | None:
        assert dep.firmware is not None
        target = dep.firmware.version
        order = compare(current, target)
        if order is None:
            return f"cannot compare running version {current!r} with {target!r}"
        if order > 0:
            if dep.allow_downgrade:
                return None  # the plan explicitly installs the approved older version
            return (f"running version {current} is newer than {target}; downgrades are "
                    "refused unless the plan allows installing the approved older version")
        if dep.min_from_version:
            base = compare(current, dep.min_from_version)
            if base is None:
                return f"cannot compare {current!r} with minimum {dep.min_from_version!r}"
            if base < 0:
                return (f"upgrade path: {current} is older than the minimum "
                        f"{dep.min_from_version} required for {target}")
        return None

    def _secondary_problem(self, dep: Deployment, t: DeploymentTarget) -> str | None:
        assert dep.firmware is not None
        if not dep.also_secondary or not t.current_secondary:
            return None  # an empty secondary slot is simply written
        order = compare(t.current_secondary, dep.firmware.version)
        if order is None:
            return (f"cannot compare the secondary image {t.current_secondary!r} with "
                    f"{dep.firmware.version!r}")
        if order > 0 and not dep.allow_downgrade:
            return (f"secondary image {t.current_secondary} is newer than "
                    f"{dep.firmware.version}; overwriting it is refused unless the plan allows "
                    "installing the approved older version")
        return None

    def _needs_secondary(self, dep: Deployment, t: DeploymentTarget) -> bool:
        assert dep.firmware is not None
        return dep.also_secondary and (
            not t.current_secondary or compare(t.current_secondary, dep.firmware.version) != 0)

    def _read_version(self, t: DeploymentTarget) -> OperationResult:
        info = t.driver.get_firmware_information()
        if info.ok:
            t.current_version = str(info.data["running"])
            secondary = info.data.get("secondary")
            t.current_secondary = str(secondary) if secondary else None
        return info

    def _secondary_note(self, dep: Deployment, t: DeploymentTarget) -> str:
        assert dep.firmware is not None
        if not dep.also_secondary:
            return ""
        if not self._needs_secondary(dep, t):
            return f"; secondary already {dep.firmware.version}"
        older = (t.current_secondary is not None
                 and compare(t.current_secondary, dep.firmware.version) == 1)
        return (f"; secondary {t.current_secondary or 'empty'} -> {dep.firmware.version}"
                + (" (DOWNGRADE, allowed by the plan)" if older else ""))

    def _preview(self, dep: Deployment) -> bool:
        assert dep.firmware is not None
        if dep.defer_preview:  # a later step of a staging plan: read at the run (preflight)
            for t in dep.targets:
                t.target_version = dep.firmware.version
                t.state = TargetState.PREVIEWED
                self._emit(dep, "preview", "ok", f"version check deferred: {dep.defer_preview}", t)
            return True
        ok = True
        for t in dep.targets:
            t.target_version = dep.firmware.version
            try:
                conn = t.driver.connect()
                if not conn.ok:
                    ok = self._fail_target(dep, t, "preview", TargetState.PREVIEW_FAILED,
                                           conn.message)
                    continue
                info = self._read_version(t)
                if not info.ok:
                    ok = self._fail_target(dep, t, "preview", TargetState.PREVIEW_FAILED,
                                           f"cannot read firmware version: {info.message}")
                    continue
                assert t.current_version is not None
                problem = (self._version_problem(dep, t.current_version)
                           or self._secondary_problem(dep, t))
                if problem:
                    ok = self._fail_target(dep, t, "preview", TargetState.PREVIEW_FAILED, problem)
                    continue
                t.state = TargetState.PREVIEWED
                same = compare(t.current_version, dep.firmware.version) == 0
                older = compare(t.current_version, dep.firmware.version) == 1
                secondary = self._secondary_note(dep, t)
                restarts = ("; the device restarts to write it"
                            if t.driver.secondary_restarts else "")
                skipped = (" (already running target; only the secondary flash will be "
                           f"written{restarts})" if self._needs_secondary(dep, t)
                           else " (already running target; will be skipped)")
                self._emit(dep, "preview", "warning" if older or "DOWNGRADE" in secondary
                           else "ok",
                           f"{t.current_version} -> {dep.firmware.version}"
                           + (skipped if same else "")
                           + (" (DOWNGRADE to the approved version, allowed by the plan)"
                              if older else "") + secondary, t)
            finally:
                t.driver.disconnect()
        return ok

    # -- approval ---------------------------------------------------------------------
    def approve(self, dep: Deployment, approver: str) -> None:
        if not dep.dry_run:
            if dep.window_start is None or dep.window_end is None:
                raise ApprovalRequiredError("Firmware approval needs a maintenance window")
            if dep.window_end <= dep.window_start:
                raise ApprovalRequiredError("Maintenance window must end after it starts")
            if (dep.window_end - dep.window_start).total_seconds() > MAX_WINDOW_HOURS * 3600:
                raise ApprovalRequiredError(
                    f"Maintenance window longer than {MAX_WINDOW_HOURS} hours")
        super().approve(dep, approver)
        self._emit(dep, "approve", "ok",
                   f"maintenance window {dep.window_start:%Y-%m-%d %H:%M} - "
                   f"{dep.window_end:%Y-%m-%d %H:%M} UTC")

    # -- execution --------------------------------------------------------------------
    def execute(self, dep: Deployment) -> DeploymentState:
        if not dep.dry_run:
            now = datetime.now(UTC)
            assert dep.window_start is not None and dep.window_end is not None
            if not dep.window_start <= now <= dep.window_end:
                raise ApprovalRequiredError(
                    f"Outside the approved maintenance window ({dep.window_start:%Y-%m-%d %H:%M}"
                    f" - {dep.window_end:%Y-%m-%d %H:%M} UTC)")
        return super().execute(dep)

    def _preflight(self, dep: Deployment) -> bool:
        ok = True
        for t in dep.targets:
            conn = t.driver.connect()
            if not conn.ok:
                ok = self._fail_target(dep, t, "preflight", TargetState.PREFLIGHT_FAILED,
                                       conn.message)
                continue
            facts = t.driver.get_device_facts()
            if t.expected_serial and facts.ok and facts.data.serial_number != t.expected_serial:
                ok = self._fail_target(
                    dep, t, "preflight", TargetState.PREFLIGHT_FAILED,
                    f"identity mismatch: inventory serial {t.expected_serial}, device reports "
                    f"{facts.data.serial_number}")
                continue
            if facts.ok:
                t.observed_serial = facts.data.serial_number
            info = self._read_version(t)
            if not info.ok:
                ok = self._fail_target(dep, t, "preflight", TargetState.PREFLIGHT_FAILED,
                                       f"cannot read firmware version: {info.message}")
                continue
            assert t.current_version is not None
            problem = (self._version_problem(dep, t.current_version)
                       or self._secondary_problem(dep, t))
            if problem:
                ok = self._fail_target(dep, t, "preflight", TargetState.PREFLIGHT_FAILED, problem)
                continue
            t.from_version = t.current_version
            t.state = TargetState.PREFLIGHT_PASSED
            self._emit(dep, "preflight", "ok",
                       f"reachable, identity ok, running {t.current_version}"
                       + (f", secondary {t.current_secondary or 'empty'}"
                          if dep.also_secondary else ""), t)
        return ok

    def _needs_upgrade(self, dep: Deployment, t: DeploymentTarget) -> bool:
        assert dep.firmware is not None and t.current_version is not None
        return compare(t.current_version, dep.firmware.version) != 0

    @staticmethod
    def _step(dep: Deployment, t: DeploymentTarget, name: str) -> OperationResult:
        assert dep.firmware is not None
        if name == "stage":
            return t.driver.stage_firmware(dep.firmware)
        if name == "install":
            return t.driver.install_firmware()
        return t.driver.reboot()

    def _write_secondary(self, dep: Deployment, t: DeploymentTarget,
                         after_restart: bool) -> tuple[str, OperationResult] | None:
        """Copy the image into the secondary slot, only while the primary runs the target."""
        assert dep.firmware is not None
        if after_restart:
            info = self._read_version(t)
            if not info.ok or compare(str(t.current_version), dep.firmware.version) != 0:
                running = t.current_version if info.ok else f"unknown ({info.message})"
                return ("check", OperationResult.failed(
                    DeviceOperation.STAGE_FIRMWARE_SECONDARY,
                    f"after the restart the device runs {running}, not "
                    f"{dep.firmware.version}; the secondary flash was not written"))
        result = t.driver.stage_firmware_secondary(dep.firmware)
        if not result.ok:
            t.secondary_failed = True
            return ("secondary", result)
        self._emit(dep, "deploy", "ok", f"secondary: {result.message or 'written'}", t)
        if result.data and result.data.get("restarting"):
            # A device that fills its other bank by a second upgrade restarts from it (D-110):
            # wait, then both banks must show the version.
            back = self._wait_until_available(dep, t)
            if not back.ok:
                t.secondary_failed = True
                return ("wait", back)
            info = self._read_version(t)
            both = (info.ok and compare(str(t.current_version), dep.firmware.version) == 0
                    and t.current_secondary is not None
                    and compare(t.current_secondary, dep.firmware.version) == 0)
            if not both:
                t.secondary_failed = True
                shown = (f"running {t.current_version}, alternate {t.current_secondary or '?'}"
                         if info.ok else info.message)
                return ("secondary", OperationResult.failed(
                    DeviceOperation.STAGE_FIRMWARE_SECONDARY,
                    f"after the second upgrade the banks show {shown}, not "
                    f"{dep.firmware.version} in both"))
            self._emit(dep, "deploy", "ok", f"both banks now hold {dep.firmware.version}", t)
        return None

    def _apply_all(self, dep: Deployment) -> bool:
        assert dep.firmware is not None
        for idx, t in enumerate(dep.targets):
            self._check_stop(dep)
            primary = self._needs_upgrade(dep, t)
            secondary = self._needs_secondary(dep, t)
            if not primary and not secondary:
                t.state = TargetState.NO_CHANGE
                self._emit(dep, "deploy", "ok", f"already running {dep.firmware.version}"
                           + self._secondary_note(dep, t), t)
                continue
            t.touched = True
            failed: tuple[str, OperationResult] | None = None
            if primary:
                for name in ("stage", "install", "reboot"):
                    result = self._step(dep, t, name)
                    if not result.ok:
                        failed = (name, result)
                        break
                    self._emit(dep, "deploy", "ok", f"{name}: {result.message or 'done'}", t)
                    self._emit_notes(dep, t, "deploy", result)  # what the device printed
                if failed is None:
                    back = self._wait_until_available(dep, t)
                    if not back.ok:
                        failed = ("wait", back)
            if failed is None and secondary:
                failed = self._write_secondary(dep, t, after_restart=primary)
            if failed is not None:
                self._check_stop(dep)  # a step ended early by a stop is not a device failure
                name, result = failed
                if not primary and result.diagnostics.get("unchanged"):
                    # Only the secondary was to be written and the device did nothing: the
                    # plan failed before any change (D-146), nothing to check or put back.
                    t.touched, t.secondary_failed, t.unchanged = False, False, True
                self._fail_target(dep, t, "deploy", TargetState.APPLY_FAILED,
                                  f"{name} failed: {result.message}")
                # What the device last printed (redacted by the driver) is the evidence a
                # technician needs, e.g. a question that was deliberately left unanswered.
                if "device_output" in result.diagnostics:
                    shown = str(result.diagnostics.get("device_output") or "").strip()
                    self._emit(dep, "deploy", "warning",
                               f"device output (last lines): {shown[-600:]}" if shown
                               else "device output: it printed nothing", t)
                if t.via == "network" and result.diagnostics.get("fetch_from"):
                    self._emit(dep, "deploy", "warning", NETWORK_FETCH_HINT, t)
                for rest in dep.targets[idx + 1:]:
                    rest.state = TargetState.SKIPPED
                    self._emit(dep, "deploy", "skipped", "not attempted after failure", rest)
                return False
            t.state = TargetState.APPLIED
        return True

    def _verify_all(self, dep: Deployment) -> bool:
        assert dep.firmware is not None
        ok = True
        for t in dep.targets:
            self._check_stop(dep)
            if t.state is TargetState.NO_CHANGE:
                continue
            info = self._read_version(t)
            if not info.ok:
                ok = self._fail_target(dep, t, "verify", TargetState.VERIFY_FAILED,
                                       f"cannot read firmware version: {info.message}")
                continue
            if compare(str(t.current_version), dep.firmware.version) != 0:
                ok = self._fail_target(dep, t, "verify", TargetState.VERIFY_FAILED,
                                       f"device runs {t.current_version}, expected "
                                       f"{dep.firmware.version}")
                continue
            if dep.also_secondary and self._needs_secondary(dep, t):
                t.secondary_failed = True
                ok = self._fail_target(dep, t, "verify", TargetState.VERIFY_FAILED,
                                       f"secondary flash holds {t.current_secondary or 'nothing'}"
                                       f", expected {dep.firmware.version}")
                continue
            if t.backup is not None:
                running = t.driver.get_running_configuration()
                if running.ok:
                    missing = self._missing_from(t.driver, t.backup.text, str(running.data))
                    if missing:
                        self._emit(dep, "verify", "warning",
                                   f"{len(missing)} configuration line(s) differ from the "
                                   f"pre-upgrade backup; review: {'; '.join(missing[:3])}", t)
            t.state = TargetState.VERIFIED
            self._emit(dep, "verify", "ok", f"running {t.current_version}"
                       + (f", secondary {t.current_secondary}" if dep.also_secondary else ""), t)
        return ok

    @staticmethod
    def _missing_from(driver: DeviceDriver, before: str, after: str) -> list[str]:
        present = driver.present_lines(after)
        return [ln for ln in driver.expected_lines(before) if ln not in present]

    def _recover(self, dep: Deployment) -> DeploymentState:
        if any(t.unchanged for t in dep.targets) and not any(t.touched for t in dep.targets):
            self._move(dep, S.FAILED, "the device did not take the file; nothing was changed")
            return dep.state
        self._move(dep, S.RECOVERING)
        all_ok = True
        for t in dep.targets:
            self._check_stop(dep)
            if not t.touched:
                continue
            t.driver.disconnect()
            conn = t.driver.connect()
            if t.secondary_failed:
                # The primary is not touched again: the device keeps booting from it.
                all_ok = False
                running = (t.current_version if conn.ok and self._read_version(t).ok
                           else "an unknown version (not reachable now)")
                cause = t.message
                t.state = TargetState.MANUAL_RECOVERY_REQUIRED
                t.message = (f"the device runs {running} and boots from its primary image; the "
                             f"secondary image was not confirmed ({cause}). "
                             f"{t.driver.secondary_check_note}, then run the plan again to "
                             "write the secondary image")
                self._emit(dep, "recover", "error", t.message, t)
                continue
            if conn.ok and self._read_version(t).ok and t.current_version == t.from_version:
                t.state = TargetState.ROLLED_BACK
                t.message = (f"still running the original version {t.from_version}; nothing to "
                             "undo. If the new image was already copied to the device it is "
                             "still stored there and may start at the next restart")
                self._emit(dep, "recover", "ok", t.message, t)
                continue
            if t.driver.missing_capabilities(DeviceOperation.ROLLBACK_FIRMWARE):
                all_ok = False
                t.state = TargetState.MANUAL_RECOVERY_REQUIRED
                t.message = ("automatic firmware rollback is not supported; restore the previous "
                             f"image ({t.from_version or 'unknown'}) manually, using console "
                             "access if the device is unreachable")
                self._emit(dep, "recover", "error", t.message, t)
                continue
            result = t.driver.rollback_firmware() if conn.ok else conn
            if result.ok:
                result = t.driver.reboot()
            if result.ok:
                result = self._wait_until_available(dep, t)
            if result.ok:
                t.state = TargetState.ROLLED_BACK
                self._read_version(t)
                self._emit(dep, "recover", "ok", f"rolled back to {t.current_version}", t)
            else:
                all_ok = False
                unreachable = "reach" in result.message.lower()
                t.state = TargetState.ROLLBACK_FAILED
                t.message = (f"rollback failed: {result.message}"
                             + ("; console or physical recovery may be required"
                                if unreachable else ""))
                self._emit(dep, "recover", "error", t.message, t)
        self._move(dep, S.ROLLED_BACK if all_ok else S.RECOVERY_REQUIRED)
        return dep.state


__all__ = ["FirmwareOrchestrator", "ResultStatus"]
