import { Anchor, Stack, Text } from '@mantine/core';
import { Link } from 'react-router';

import { Notice } from '../../components/Notice';
import { useDrivers, usePolicy } from '../../hooks/queries';
import { paths } from '../../paths';
import type { Device, Via } from '../../types/api';

/**
 * Where a change to a device on a live site runs, said before the click (D-144). At its network
 * address (through the BFW) a real device counts as a production device (D-135), so a plan there
 * needs Plans on production devices; otherwise UNDM uses its bench address, if it answers there.
 * A device whose file goes over its console cable says so. Shown only for a real device with a
 * network address. With Where it runs: Bench address only (D-146) it says where to connect.
 */
export function LiveSiteHint({ device, via = null }: { device: Device; via?: Via | null }) {
  const policy = usePolicy();
  const drivers = useDrivers();
  if (device.environment === 'simulated' || !device.network_address) return null;
  const caps = device.capabilities;
  const overConsole = caps.includes('supports_serial_console') && !caps.includes('supports_ssh');
  const safety = <Anchor component={Link} to={paths.settings('safety')} size="sm">Settings → Safety</Anchor>;
  if (overConsole) {
    return (
      <Notice kind="settled" compact live={false} title="On a live site">
        Its network address ({device.network_address}) is read only: its file goes over its console cable, so connect the
        cable to this PC. Real-device changes apply ({safety}).
      </Notice>
    );
  }
  if (via === 'bench') {
    return (
      <Notice kind="settled" compact live={false} title="At its bench address only">
        UNDM uses its bench address ({device.management_address || 'none'}) and nothing else: connect this PC to its bench
        port. Its network address ({device.network_address}) is not tried.
      </Notice>
    );
  }
  const on = !!policy.data?.allow_production_deployments;
  const note = drivers.data?.find((d) => d.driver_id === device.driver_id)?.reload_network_note;
  return (
    <Notice kind="caution" compact live={false} title="On a live site">
      <Stack gap={4}>
        <Text size="sm" component="div">
          UNDM tries its network address ({device.network_address}) first. There it counts as a production device: the plan
          needs <b>Plans on production devices</b> (now <b>{on ? 'on' : 'off'}</b>, {safety}) and Real-device changes.
          {on ? '' : ` Otherwise UNDM uses its bench address (${device.management_address || 'none'}), if it answers there.`}
        </Text>
        {note && <Text size="sm">{note}</Text>}
      </Stack>
    </Notice>
  );
}
