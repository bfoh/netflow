import { Anchor, Button, Card, Code, Group, Stack, Text, Textarea, ThemeIcon, Title } from '@mantine/core';
import { InlineStatus } from '../../components/InlineStatus';
import { Tag } from '../../components/Badges';
import { IconCheck, IconDownload, IconExternalLink, IconPlugConnected } from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router';

import { DialogError } from '../../components/ConfirmDialog';
import { useAction, useConfigs, useFirmwareImages, useGuided } from '../../hooks/queries';
import { api } from '../../services/api';
import { fmtDate } from '../../services/format';
import type { Device, GuidedStepState } from '../../types/api';
import { type Choice, planSteps } from './choices';
import type { Role } from './roles';
import { ReasonButton } from '../../components/ReasonButton';
import { paths } from '../../paths';
import { ScfDownload } from '../files/ScfDownload';

const short = (sha: string | null) => (sha ? `${sha.slice(0, 12)}…` : '');
/** What to write in a step's note: copied from the portal's screen (UNDM does not know its menus). */
const NOTE_HELP: Partial<Record<GuidedStepState['kind'], string>> = {
  software: 'Copy from the portal: the page where you loaded it, and the active version after the restart.',
  file: 'Copy from the portal: the page where you loaded it, and what it reported.',
};

/** A device staged by a person in its own portal (the Flexi BBU, D-117): UNDM checks the portal
 *  answers, hands out the files and records each step. It never logs in to the device. */
export function GuidedRun({ role, device, choice }: { role: Role; device: Device; choice: Choice }) {
  const guided = useGuided(device.id);
  const images = useFirmwareImages();
  const configs = useConfigs(device.id);
  const image = images.data?.find((i) => i.id === choice.imageId);
  const scf = configs.data?.find((v) => v.id === choice.fileId);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const done = useAction((step: string) => api.guidedDone(device.id, step, {
    note: notes[step] ?? '', image_id: choice.imageId, version_id: choice.fileId,
  }), (g) => `${device.name}: ${g.steps.filter((s) => s.done_by).length} of ${g.steps.length} steps recorded`, { errorInDialog: true });
  const undo = useAction((step: string) => api.guidedUndo(device.id, step), 'Step cleared');
  const steps = guided.data?.steps ?? [];
  const next = steps.find((s) => !s.done_by);
  const { missing } = planSteps(role, choice, device);
  const real = device.environment !== 'simulated';

  const what = (s: GuidedStepState) => {
    if (s.kind === 'software') {
      return image ? (
        <Stack gap={2}>
          <Text size="sm" style={{ overflowWrap: 'anywhere' }}>{image.filename} · {image.version}</Text>
          <Text size="xs">SHA-256</Text>
          <Code block style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-all' }}>{image.sha256}</Code>
          <Anchor size="xs" href={api.firmwareFileUrl(image.id)}><IconDownload size={12} /> Download it from UNDM</Anchor>
        </Stack>
      ) : <InlineStatus tone="warning" size="sm">Choose the software package in <Anchor component={Link} to={paths.stage(device.project_id, 1)} size="sm">step 2</Anchor>.</InlineStatus>;
    }
    if (s.kind === 'file') {
      return scf ? (
        <Stack gap={2}>
          <Text size="sm" style={{ overflowWrap: 'anywhere' }}>{scf.reference}</Text>
          <Anchor size="xs" href={api.guidedFileUrl(device.id, scf.id)}><IconDownload size={12} /> Download the SCF (as the team writes it)</Anchor>
        </Stack>
      ) : <InlineStatus tone="warning" size="sm">Generate or choose the SCF in <Anchor component={Link} to={paths.stage(device.project_id, 1)} size="sm">step 2</Anchor>.</InlineStatus>;
    }
    return null;
  };

  return (
    <Card withBorder>
      <Group justify="space-between" mb="xs" wrap="nowrap">
        <div>
          <Title order={3}>{device.name}</Title>
          <Text size="xs" c="dimmed">{role.title} · {device.management_address} · by hand in its portal</Text>
        </div>
        {steps.length > 0 && !next && <Tag tone="success" variant="filled">Staged</Tag>}
      </Group>
      <Stack gap="xs">
        {real && device.management_address && (
          <Group gap="xs">
            <Button size="xs" variant="light" component="a" href={`https://${device.management_address}`} target="_blank" rel="noreferrer"
              rightSection={<IconExternalLink size={12} />}>Open its portal</Button>
            <Text size="xs" c="dimmed">UNDM never logs in to it: you log in and work in the portal; UNDM records each step.</Text>
          </Group>
        )}
        {/* What the person takes to the portal, outside UNDM, from the start (D-143). */}
        {(image || scf) && (
          <Stack gap={4}>
            <Text size="sm" fw={600}>For the portal</Text>
            {image && (
              <Group gap="xs" wrap="wrap">
                <Button size="xs" variant="light" component="a" href={api.firmwareFileUrl(image.id)} download
                  leftSection={<IconDownload size={14} />}>Download the software package</Button>
                <Text size="xs" c="dimmed" style={{ overflowWrap: 'anywhere' }}>{image.filename} · {image.version}</Text>
              </Group>
            )}
            {scf && <ScfDownload device={device} version={scf} />}
          </Stack>
        )}
        {missing.length > 0 && <InlineStatus tone="warning" size="xs">Still needed: {missing.join(', ')} (<Anchor component={Link} to={paths.stage(device.project_id, 1)} size="xs">step 2</Anchor>).</InlineStatus>}
        {steps.map((s, i) => (
          <Stack key={s.key} gap={4} pl="xs" style={{ borderLeft: `3px solid var(--mantine-color-${s.done_by ? 'teal' : s === next ? 'blue' : 'gray'}-4)` }}>
            <Group gap="xs" wrap="nowrap">
              {s.done_by && <ThemeIcon size="sm" color="teal" variant="light"><IconCheck size={12} /></ThemeIcon>}
              <Text size="sm" fw={s === next ? 600 : 400} c={!s.done_by && s !== next ? 'dimmed' : undefined}>{i + 1}. {s.title}</Text>
            </Group>
            {s.done_by ? (
              <Stack gap={2}>
                <Text size="xs" c="dimmed">By {s.done_by}{s.done_at ? `, ${fmtDate(s.done_at)}` : ''}{s.note ? ` · ${s.note}` : ''}</Text>
                {s.file_name && <Text size="xs" c="dimmed" style={{ overflowWrap: 'anywhere' }}>{s.file_name} · SHA-256 <span title={s.file_sha256 ?? ''}>{short(s.file_sha256)}</span></Text>}
                <Group><Button size="compact-xs" variant="subtle" color="gray" loading={undo.isPending && undo.variables === s.key}
                  onClick={() => undo.mutate(s.key)}>Undo (and the steps after it)</Button></Group>
              </Stack>
            ) : s === next ? (
              <Stack gap={6}>
                <Text size="xs">{s.detail}</Text>
                {what(s)}
                {s.note_label && <Textarea label={s.note_label} description={NOTE_HELP[s.kind]} autosize minRows={1} maw={520}
                  value={notes[s.key] ?? ''} onChange={(e) => { const v = e.currentTarget.value; setNotes((n) => ({ ...n, [s.key]: v })); }} />}
                <Group align="flex-start">
                  <ReasonButton reason={s.kind === 'software' && !image ? 'Choose the image in step 2 first.' : s.kind === 'file' && !scf ? 'Choose the SCF file in step 2 first.' : 'Write at least 3 characters above first.'} size="xs" loading={done.isPending} leftSection={s.kind === 'check' ? <IconPlugConnected size={14} /> : <IconCheck size={14} />}
                    disabled={(s.kind === 'software' && !image) || (s.kind === 'file' && !scf) || (!!s.note_label && (notes[s.key] ?? '').trim().length < 3)}
                    onClick={() => done.mutate(s.key)}>{s.kind === 'check' ? 'Check now' : 'Done'}</ReasonButton>
                </Group>
              </Stack>
            ) : null}
          </Stack>
        ))}
        <DialogError error={done.error ?? undo.error} />
      </Stack>
    </Card>
  );
}
