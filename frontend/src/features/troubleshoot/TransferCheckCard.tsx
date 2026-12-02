import { Button, Card, Code, CopyButton, Group, Stack, Text, Title } from '@mantine/core';
import { IconShieldSearch } from '@tabler/icons-react';
import { useState } from 'react';

import type { Tone } from '../../components/Badges';
import { DialogError } from '../../components/ConfirmDialog';
import { InlineStatus } from '../../components/InlineStatus';
import { useAction } from '../../hooks/queries';
import { api } from '../../services/api';
import type { Device, TransferCheck, TransferCheckPart } from '../../types/api';
import { transferCheckText } from './transferText';

const TONE: Record<TransferCheckPart['outcome'], Exclude<Tone, 'simulated'>> = {
  allowed: 'success', off: 'success', blocked: 'danger', denied: 'danger',
  unknown: 'warning', not_here: 'neutral', simulated: 'neutral',
};
const WORD: Record<TransferCheckPart['outcome'], string> = {
  allowed: 'Lets it through', off: 'Firewall off', blocked: 'Drops it', denied: 'Drops it',
  unknown: 'Cannot tell', not_here: 'Not checked', simulated: 'Not checked',
};

function Part({ label, part }: { label: string; part: TransferCheckPart }) {
  return (
    <Stack gap={4}>
      <InlineStatus tone={TONE[part.outcome]} size="sm"><b>{label}: {WORD[part.outcome]}.</b> {part.text}</InlineStatus>
      {part.command && (
        <Stack gap={4} pl="lg">
          <Text size="xs" c="dimmed">To let it in, a person with administrator rights can run this in PowerShell as
            administrator. UNDM never runs it.</Text>
          <Code block style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-all' }}>{part.command}</Code>
          <Group><CopyButton value={part.command}>
            {({ copied, copy }) => <Button size="xs" variant="default" onClick={copy}>{copied ? 'Copied' : 'Copy command'}</Button>}
          </CopyButton></Group>
        </Stack>
      )}
      {!!part.notes?.length && <Text size="xs" c="dimmed" pl="lg">UNDM assumes: {part.notes.join('; ')}.</Text>}
    </Stack>
  );
}

/**
 * Why a device's request for a file may not reach UNDM at its network address (D-147): this PC's
 * Windows firewall on the adapter towards the BFW, and the policies in the BFW's files UNDM holds
 * (not its running configuration). Read only: nothing is sent to the BFW or the device and
 * nothing on this PC is changed.
 */
export function TransferCheckCard({ device }: { device: Device }) {
  const [result, setResult] = useState<TransferCheck | null>(null);
  const run = useAction(() => api.transferCheck(device.project_id, device.id), undefined, { errorInDialog: true });
  if (!device.network_address) return null;
  return (
    <Card withBorder>
      <Title order={2} mb="xs">File transfers to this device</Title>
      <Text size="sm" mb="sm">
        At its network address ({device.network_address}) the device fetches its files from this PC through the BFW
        (TFTP, UDP 69). UNDM reads this PC's firewall and the BFW's policies in the files it holds; nothing is changed.
      </Text>
      <Group>
        <Button leftSection={<IconShieldSearch size={16} />} loading={run.isPending}
          onClick={() => run.mutate(undefined, { onSuccess: setResult })}>Check the way for file transfers</Button>
        {run.isPending && <Text size="xs" c="dimmed">Reading this PC's firewall can take up to a minute.</Text>}
      </Group>
      <DialogError error={run.error} />
      {result && (
        <Stack gap="sm" mt="md" aria-live="polite">
          <Part label="This PC" part={result.pc} />
          <Part label="The BFW's files" part={result.bfw} />
          <Group justify="flex-end"><CopyButton value={transferCheckText(result)}>
            {({ copied, copy }) => <Button size="xs" variant="default" onClick={copy}>{copied ? 'Copied' : 'Copy'}</Button>}
          </CopyButton></Group>
        </Stack>
      )}
    </Card>
  );
}
