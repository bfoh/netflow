import { Anchor, Button, Group, Stack, Text, Textarea } from '@mantine/core';
import { IconExternalLink } from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router';

import { DialogError } from '../../components/ConfirmDialog';
import { InlineStatus } from '../../components/InlineStatus';
import { ReasonButton } from '../../components/ReasonButton';
import { useAction, useConfigs, useGuided } from '../../hooks/queries';
import { paths } from '../../paths';
import { api } from '../../services/api';
import { fmtDate } from '../../services/format';
import type { Device } from '../../types/api';
import { FileSource } from '../files/FileSource';
import { latestFile } from '../files/fileWords';
import { ScfDownload } from '../files/ScfDownload';

/**
 * A new SCF on a staged BBU (D-144): a person loads it in the BBU's portal, outside UNDM
 * (D-117); UNDM hands out the file (D-143) and records it again. Recording undoes its earlier
 * file step (and the steps after it), then records the new file and those steps with the
 * person's notes, in order (services/guided.py keeps the order and the audit log the history).
 */
export function ScfByHand({ device }: { device: Device }) {
  const guided = useGuided(device.id);
  const configs = useConfigs(device.id);
  const scf = latestFile(configs.data);
  const steps = guided.data?.steps ?? [];
  const at = steps.findIndex((s) => s.kind === 'file');
  const fileStep = at >= 0 ? steps[at] : undefined;
  const before = at >= 0 ? steps.slice(0, at) : [];
  const after = at >= 0 ? steps.slice(at + 1) : [];
  const [notes, setNotes] = useState<Record<string, string>>({});
  const record = useAction(async () => {
    if (fileStep!.done_by) await api.guidedUndo(device.id, fileStep!.key);
    await api.guidedDone(device.id, fileStep!.key, { note: notes[fileStep!.key] ?? '', version_id: scf!.id });
    let last = null;
    for (const s of after) last = await api.guidedDone(device.id, s.key, { note: notes[s.key] ?? '' });
    return last;
  }, `${device.name}: the new SCF is recorded`, { errorInDialog: true });
  if (guided.isLoading) return null;
  if (!fileStep) return <Text size="sm">UNDM records no file step for this model.</Text>;
  const notStaged = before.find((s) => !s.done_by);
  if (notStaged) {
    return (
      <InlineStatus tone="warning" size="sm">Not staged yet ({notStaged.title} is not recorded): stage it first in{' '}
        <Anchor component={Link} to={paths.stage(device.project_id, 3)} size="sm">Stage a system</Anchor>.</InlineStatus>
    );
  }
  const short = (s: typeof steps[number]) => (notes[s.key] ?? '').trim().length < 3;
  const why = !scf ? 'Make or import its new SCF first (above).'
    : short(fileStep) ? `Write what the portal reported for the SCF (at least 3 characters).`
      : after.find((s) => s.note_label && short(s)) ? 'Write what the portal shows afterwards (at least 3 characters).' : null;
  return (
    <Stack gap="xs" maw={620}>
      <Text size="sm" fw={600}>1. Its new SCF</Text>
      {scf ? <Text size="xs">{scf.reference || 'SCF'} · {fmtDate(scf.created_at)}</Text>
        : <Text size="xs" c="dimmed">No SCF yet.</Text>}
      <FileSource device={device} compact />
      {scf && <ScfDownload device={device} version={scf} name={false} />}
      <Text size="sm" fw={600} mt="xs">2. Load it in its portal</Text>
      {device.environment !== 'simulated' && device.management_address && (
        <Group gap="xs">
          <Button size="xs" variant="light" component="a" href={`https://${device.management_address}`} target="_blank" rel="noreferrer"
            rightSection={<IconExternalLink size={12} />}>Open its portal</Button>
          <Text size="xs" c="dimmed">You log in and load it there; UNDM never logs in to it.</Text>
        </Group>
      )}
      <Text size="xs" c="dimmed">{fileStep.detail}</Text>
      <Text size="sm" fw={600} mt="xs">3. Record it</Text>
      {fileStep.done_by && <Text size="xs" c="dimmed">Recorded now: {fileStep.file_name ?? 'its earlier SCF'} by {fileStep.done_by}
        {fileStep.done_at ? `, ${fmtDate(fileStep.done_at)}` : ''}. Recording the new one replaces it (the audit log keeps both).</Text>}
      {[fileStep, ...after].filter((s) => s.note_label).map((s) => (
        <Textarea key={s.key} label={s.note_label} autosize minRows={1} value={notes[s.key] ?? ''}
          onChange={(e) => { const v = e.currentTarget.value; setNotes((n) => ({ ...n, [s.key]: v })); }} />
      ))}
      <DialogError error={record.error} />
      <Group align="flex-start">
        <ReasonButton disabled={!!why} reason={why} loading={record.isPending} onClick={() => record.mutate(undefined)}>
          Record the new SCF</ReasonButton>
      </Group>
    </Stack>
  );
}
