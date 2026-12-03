import type { DeploymentTarget, Device, Via } from '../../types/api';

/** Where UNDM reached the device for this plan (D-146), and whether that was the person's choice. */
export function whereItRan(t: Pick<DeploymentTarget, 'via' | 'address'>, chosen?: Via | null): string {
  const at = t.via === 'network' ? `at its network address ${t.address ?? ''}`.trim()
    : t.address ? `at its bench address ${t.address}` : 'over its console cable';
  return chosen ? `${at} (chosen: ${chosen} address only)` : at;
}

/** On the bench it is reached over its console cable only (the modem, D-116). */
export function overCable(d: Device): boolean {
  const bench = d.connection?.paths?.find((p) => p.via === 'bench');
  if (bench) return bench.console;
  return d.capabilities.includes('supports_serial_console') && !d.capabilities.includes('supports_ssh');
}

/** At its network address UNDM can do what the plan needs (``need``, a capability): the driver it uses
 *  there has it (D-135). The modem's file is loaded there over SSH (D-156); a device whose network
 *  driver only reads has nothing to choose. */
export function networkCan(d: Device, need: string): boolean {
  if (!d.network_address) return false;
  const way = d.connection?.paths?.find((p) => p.via === 'network');
  if (way) return way.capabilities.includes(need);
  return !overCable(d);
}
