import { api } from '../../services/api';
import type { ConfigVersion, Device } from '../../types/api';
import { fmtDate } from '../../services/format';
import { assignRoles, ROLES, type RoleKey } from '../stage/roles';
import { TEMPLATE_ROLES } from '../stage/zone';

/** Made by UNDM from the team's template for the system's zone (D-111, D-139). */
export const fromTeamTemplate = (v: Pick<ConfigVersion, 'verification'>) => v.verification === 'generated_from_team_template';

/** Where a file came from, in the person's words (D-139): one wording on every page. */
export function fileOrigin(v: Pick<ConfigVersion, 'kind' | 'verification'>): string {
  if (fromTeamTemplate(v)) return "made from the team's template";
  if (v.kind === 'generated') return 'made from its Intended settings';
  if (v.kind === 'backup') return 'backup read from the device';
  return 'imported';
}

/** One line for a file in every list: its name, where it came from and when. */
export function fileLabel(v: ConfigVersion): string {
  return `${v.reference || 'file'} · ${fileOrigin(v)} · ${fmtDate(v.created_at)}`;
}

/** The team's models: their files come from the team's templates or are imported, never from
 *  Intended settings (product owner, 2026-12-01). */
export const isTeamModel = (d: Pick<Device, 'model'>) => ROLES.some((r) => r.model === d.model);

/** The team templates that make this device's files (the FortiGate has two: base and site),
 *  found from its role in the system as Stage a system assigns them. */
export function teamTemplatesFor(device: Device, devices: Device[]) {
  const roles = assignRoles(devices);
  const key = (Object.keys(roles) as RoleKey[]).find((k) => roles[k]?.id === device.id);
  return key ? TEMPLATE_ROLES.filter((t) => t.wizardRole === key) : [];
}

/** A caution about how far a file was checked, in words; none for the team's templates. */
export function fileCaution(v: Pick<ConfigVersion, 'verification'>): string | null {
  switch (v.verification) {
    case '': case 'generated_from_team_template': return null;
    case 'user_supplied_not_validated': return 'loaded exactly as written';
    case 'docs_reviewed_not_lab_verified': return 'template not yet verified on lab equipment';
    default: return v.verification.replaceAll('_', ' ');
  }
}

/** A device staged by hand in its own portal (the Flexi BBU, D-117). */
export const stagedByHand = (device: Device) => device.capabilities.includes('supports_guided_staging');

/** Its newest file that is not a backup: the SCF it gets. Lists come newest first. */
export const latestFile = (files: ConfigVersion[] | undefined) => (files ?? []).find((v) => v.kind !== 'backup');

/** The address of the file as it is handed out: byte for byte as the team writes it, under its own name. */
export const handedOutUrl = (device: Device, version: ConfigVersion) => api.guidedFileUrl(device.id, version.id);
