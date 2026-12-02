import type { DeploymentTarget, Via } from '../../types/api';

/** Where UNDM reached the device for this plan (D-146), and whether that was the person's choice. */
export function whereItRan(t: Pick<DeploymentTarget, 'via' | 'address'>, chosen?: Via | null): string {
  const at = t.via === 'network' ? `at its network address ${t.address ?? ''}`.trim()
    : t.address ? `at its bench address ${t.address}` : 'over its console cable';
  return chosen ? `${at} (chosen: ${chosen} address only)` : at;
}
