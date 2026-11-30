import { Box, Tooltip } from '@mantine/core';

import type { Reachability } from '../../services/api';

const LOOK: Record<string, { color: string; label: string }> = {
  answers: { color: 'var(--mantine-color-teal-6)', label: 'Answers on its management port' },
  no_answer: { color: 'var(--mantine-color-red-6)', label: 'No answer on its management port' },
  simulated: { color: 'var(--mantine-color-violet-4)', label: 'Simulated device' },
  no_address: { color: 'var(--mantine-color-gray-5)', label: 'No management address' },
};

/** A dot for the live reachability of a device (D-099); grey while not yet known. It says at which of its
 * addresses it answered: UNDM tries its network address first, then its bench address (D-135). */
export function ReachDot({ row }: { row?: Reachability }) {
  const base = (row && LOOK[row.state]) || { color: 'var(--mantine-color-gray-4)', label: 'Checking…' };
  const where = row?.address && row.state === 'answers' ? ` at its ${row.via === 'network' ? 'network' : 'bench'} address ${row.address}` : '';
  const look = { ...base, label: base.label + where };
  return (
    <Tooltip label={look.label}>
      <Box component="span" role="img" aria-label={look.label}
        style={{ display: 'inline-block', width: 9, height: 9, borderRadius: 9, background: look.color, flexShrink: 0 }} />
    </Tooltip>
  );
}
