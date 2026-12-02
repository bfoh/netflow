import { Radio, Stack } from '@mantine/core';

import type { Device, Via } from '../../types/api';

/**
 * Where a plan that sends something to a device runs (D-146): its network address first (through
 * the BFW, then its bench address if that does not answer, D-135), or its bench address only. A
 * plan on a staged device on a live site can be run on the bench again. Shown only when a chosen
 * device has a network address; without one there is nothing to choose.
 */
export function WhereItRuns({ devices, value, onChange }: {
  devices: Device[]; value: Via | null; onChange: (via: Via | null) => void;
}) {
  // A file that goes over the console cable (the modem) has nothing to choose.
  const overConsole = (d: Device) => d.capabilities.includes('supports_serial_console') && !d.capabilities.includes('supports_ssh');
  const withNetwork = devices.filter((d) => d.network_address && !overConsole(d));
  if (withNetwork.length === 0) return null;
  const one = devices.length === 1 ? devices[0] : null;
  const network = one?.network_address ? ` (${one.network_address})` : '';
  const bench = one ? ` (${one.management_address || 'none'})` : '';
  return (
    <Radio.Group label="Where it runs" value={value ?? 'first'} onChange={(v) => onChange(v === 'bench' ? 'bench' : null)}>
      <Stack gap={6} mt={4}>
        <Radio value="first" label="Network address first"
          description={`At ${one ? 'its' : 'each device’s'} network address${network}, through the BFW; else at its bench address, if it answers there.`} />
        <Radio value="bench" label="Bench address only"
          description={`At ${one ? 'its' : 'each device’s'} bench address${bench} only: this PC on the bench port. Files are fetched from this PC directly, not through the BFW.`} />
      </Stack>
    </Radio.Group>
  );
}
