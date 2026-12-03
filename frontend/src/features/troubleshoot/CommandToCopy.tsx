import { Button, Code, CopyButton, Group, Stack, Text } from '@mantine/core';

/** A command UNDM suggests and never runs (D-147), with Copy. */
export function CommandToCopy({ command, note }: { command: string; note: string }) {
  return (
    <Stack gap={4} pl="lg">
      <Text size="xs" c="dimmed">{note}</Text>
      <Code block style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-all' }}>{command}</Code>
      <Group><CopyButton value={command}>
        {({ copied, copy }) => <Button size="xs" variant="default" onClick={copy}>{copied ? 'Copied' : 'Copy command'}</Button>}
      </CopyButton></Group>
    </Stack>
  );
}

const MARK = ' Command to copy (PowerShell as administrator): ';
export const ADMIN_NOTE = 'To let it in, a person with administrator rights can run this in PowerShell as administrator. UNDM never runs it.';

/**
 * One of a plan's "Checked …" lines for a device whose file request never arrived (D-147, D-148),
 * shown on its row: its words, and the command it carries in a block to copy.
 */
export function CheckLine({ message, ok }: { message: string; ok: boolean }) {
  const at = message.indexOf(MARK);
  const text = at < 0 ? message : message.slice(0, at);
  const command = at < 0 ? null : message.slice(at + MARK.length).trim();
  return (
    <Stack gap={4}>
      <Text size="sm" c={ok ? 'teal.8' : 'orange.9'}>{text}</Text>
      {command && <CommandToCopy command={command} note={ADMIN_NOTE} />}
    </Stack>
  );
}
