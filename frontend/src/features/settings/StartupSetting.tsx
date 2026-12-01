import { Stack, Text } from '@mantine/core';

import { CopyCommand } from '../network/CopyCommand';

/**
 * A setting that UNDM reads when it starts, not from this page (D-142): what to do, in one
 * place, with the line to copy. Only Settings → Safety shows it; other pages link there.
 */
export function StartupSetting({ line, on, fixed = false }: { line: string; on: boolean; fixed?: boolean }) {
  return (
    <Stack gap={4}>
      <Text size="xs" c="dimmed">
        {fixed
          ? <>Fixed when UNDM starts. To change it here, delete this line from the file <b>backend\.env</b> on this PC, then restart UNDM:</>
          : on
          ? <>Set when UNDM starts. To turn it off, delete this line from the file <b>backend\.env</b> on this PC, then restart UNDM:</>
          : <>Set when UNDM starts. To turn it on, add this line to the file <b>backend\.env</b> on this PC, then restart UNDM:</>}
      </Text>
      <CopyCommand value={line} label="the line" />
    </Stack>
  );
}
