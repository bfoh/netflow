import type { ConfigInspection, Device, Policy } from '../../types/api';
import { keptPreviousLogin } from '../stage/choices';
import { ROLES } from '../stage/roles';

/**
 * What a plan needs before it can be made, in the person's words (D-139): the same checks
 * the server makes, said before the click so the button can say why it waits. The server
 * keeps checking; these only move the answer forward.
 */

/** UNDM can load a file into this device (the BBU is staged by hand in its portal). */
export const canLoadFiles = (d: Device) => d.capabilities.includes('supports_configuration_apply');

export function cannotLoadWhy(d: Device): string {
  return d.capabilities.includes('supports_guided_staging')
    ? `${d.name} is staged by hand in its portal: UNDM hands out its files in Stage a system and never loads them itself.`
    : `UNDM cannot load a file into ${d.name}'s model.`;
}

/** Why a real device's complete file needs a "login after loading", or null (D-092, D-102). */
export function loginAfterNeeded(d: Device): string | null {
  if (d.environment === 'simulated') return null;
  const role = ROLES.find((r) => r.model === d.model && r.loginAfter);
  if (role?.loginAfter) return role.loginAfter;
  if (keptPreviousLogin(d)) return 'the switch kept its previous password; its file sets the approved one: choose the approved login';
  return null;
}

/** Why this device's file is not ready for a plan, or null. */
export function fileProblem(d: Device, { versionId, report, loginAfter, dryRun }: {
  versionId?: string | null; report?: ConfigInspection | null; loginAfter?: string | null; dryRun?: boolean;
}): string | null {
  if (!canLoadFiles(d)) return cannotLoadWhy(d);
  if (!versionId) return `Choose or make a file for ${d.name} (in its row).`;
  if (!report) return null;
  if (report.problems.length) return `${d.name}'s file has problems (listed under it): it cannot be loaded as it is.`;
  if (report.blocked_reason) return `${d.name}'s file cannot be loaded yet: ${report.blocked_reason}`;
  if (dryRun) return null;
  const missing = report.missing_settings?.[0];
  if (missing) return `${d.name}'s file needs a setting that is not set: ${missing.where} (see its row).`;
  const login = report.apply_mode === 'replace' ? loginAfterNeeded(d) : null;
  if (login && !loginAfter) return `Choose the login after loading for ${d.name}: ${login}.`;
  return null;
}

/** Why the safety switches stop this plan, or null. Turned on in place with SafetyHint. */
export function safetyProblem(devices: Device[], policy: Policy | undefined, { dryRun = false, firmware = false } = {}): string | null {
  const real = devices.filter((d) => d.environment !== 'simulated');
  if (!policy || dryRun || real.length === 0) return null;
  if (!policy.enable_real_device_writes) return 'Real-device changes are off: turn them on below, or make a dry run.';
  if (firmware && !policy.enable_real_device_firmware) return 'Firmware changes are off: turn them on below, or make a dry run.';
  const production = real.find((d) => d.environment === 'production');
  if (production && !policy.allow_production_deployments) {
    return `${production.name} is a production device: changes to production devices are off (start-up setting).`;
  }
  return null;
}
