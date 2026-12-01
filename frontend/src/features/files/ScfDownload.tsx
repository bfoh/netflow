import { Button, Group, Text } from '@mantine/core';
import { IconDownload } from '@tabler/icons-react';

import type { ConfigVersion, Device } from '../../types/api';
import { handedOutUrl } from './fileWords';

/**
 * Download a hand-staged device's SCF, to load it in its portal outside UNDM (D-143). The same
 * file as the guided run and step 2's zip hand out: byte for byte as the team writes it.
 */
export function ScfDownload({ device, version, name = true, size = 'xs' }: {
  device: Device; version: ConfigVersion; name?: boolean; size?: 'xs' | 'sm';
}) {
  return (
    <Group gap="xs" wrap="wrap">
      <Button size={size} variant="light" component="a" href={handedOutUrl(device, version)} download
        leftSection={<IconDownload size={14} />}>Download the SCF</Button>
      {name && <Text size="xs" c="dimmed" style={{ overflowWrap: 'anywhere' }}>{version.reference || 'SCF'}</Text>}
    </Group>
  );
}
