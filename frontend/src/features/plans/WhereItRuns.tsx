import { Radio, Stack } from '@mantine/core';

import type { Device, Via } from '../../types/api';
import { networkCan, overCable } from './where';

/**
 * Where a plan that sends something to a device runs (D-146): its network address first (through
 * the BFW, then its bench address if that does not answer, D-135), or its bench address only. A
 * plan on a staged device on a live site can be run on the bench again. Shown only when a chosen
 * device can do what the plan needs (``need``) at its network address; otherwise there is nothing
 * to choose. The modem's bench way is its console cable; at its network address its file goes over
 * SSH (D-156).
 */
export function WhereItRuns({ devices, value, onChange, need = 'supports_configuration_apply' }: {
  devices: Device[]; value: Via | null; onChange: (via: Via | null) => void; need?: string;
}) {
  const withNetwork = devices.filter((d) => networkCan(d, need));
  if (withNetwork.length === 0) return null;
  const one = devices.length === 1 ? devices[0] : null;
  const network = one?.network_address ? ` (${one.network_address})` : '';
  if (one && overCable(one)) {
    return (
      <Radio.Group label="Where it runs" value={value ?? 'first'} onChange={(v) => onChange(v === 'bench' ? 'bench' : null)}>
        <Stack gap={6} mt={4}>
          <Radio value="first" label="Network address first"
            description={`At its network address${network}, over SSH through the BFW; else over its console cable, if it is connected to this PC.`} />
          <Radio value="bench" label="Console cable only"
            description="Over its console cable only: connect the cable to this PC (the serial port saved on its device page). Its network address is not tried." />
        </Stack>
      </Radio.Group>
    );
  }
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
