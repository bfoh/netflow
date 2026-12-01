import { Anchor, Button, FileButton, Group, Stack, Text } from '@mantine/core';
import { IconFileCode, IconUpload } from '@tabler/icons-react';
import { useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router';

import { DialogError } from '../../components/ConfirmDialog';
import { ReasonButton } from '../../components/ReasonButton';
import { useAction, useProject, useProjectDevices, useTemplates } from '../../hooks/queries';
import { paths } from '../../paths';
import { api } from '../../services/api';
import type { ConfigVersion, Device, GeneratedFile, TemplateRole } from '../../types/api';
import { ZoneField } from '../stage/GeneratePanel';
import { teamTemplatesFor } from './fileWords';

const MAX_IMPORT_BYTES = 2 * 1024 * 1024;

/** "Import a file…": the same button and words everywhere a file can be imported (D-139). */
export function ImportFileButton({ device, onImported, size = 'sm' }: {
  device: Device; onImported?: (v: ConfigVersion) => void; size?: 'xs' | 'sm';
}) {
  const qc = useQueryClient();
  const imp = useAction(async (file: File) => {
    if (file.size > MAX_IMPORT_BYTES) throw new Error('The file is larger than 2 MiB');
    return api.importConfig(device.id, file.name, await file.text());
  }, (v) => `${v.reference} imported and checked`);
  return (
    <FileButton accept=".cfg,.conf,.txt,.config,.pcc,.xml,text/plain" onChange={(f) => {
      if (f) imp.mutate(f, { onSuccess: (v) => { void qc.invalidateQueries({ queryKey: ['configs', device.id] }); onImported?.(v); } });
    }}>
      {(props) => <Button {...props} size={size} variant="default" leftSection={<IconUpload size={14} />} loading={imp.isPending}>Import a file…</Button>}
    </FileButton>
  );
}

/**
 * How this device gets its file (D-139), wherever UNDM needs one: for the team's devices,
 * "Generate from the team's template" for the system's zone (and B number for the modem and the
 * BBU), with what is missing for that said and fixable here; for every device, "Import a file…".
 * `compact` (a table row) links to Stage a system for the zone instead of showing its fields.
 */
export function FileSource({ device, onMade, compact = false, generateOnly = false, zoneHere = false }: {
  device: Device; onMade?: (made: GeneratedFile[] | ConfigVersion) => void; compact?: boolean;
  /** Where the page has its own "Import a file…" (Stage a system, step 2). */
  generateOnly?: boolean;
  /** The zone and B number fields are on this page already (Stage a system, step 1). */
  zoneHere?: boolean;
}) {
  const project = useProject(device.project_id);
  const devices = useProjectDevices(device.project_id);
  const templates = useTemplates();
  const qc = useQueryClient();
  const mine = teamTemplatesFor(device, devices.data ?? []);
  const have = new Set((templates.data ?? []).map((t) => t.role));
  const p = project.data;
  const needsSystem = mine.some((t) => t.system) && !p?.system_id;
  const missingTemplates = mine.filter((t) => !have.has(t.role));
  const generate = useAction(() => api.generateFiles(device.project_id,
    Object.fromEntries(mine.map((t) => [t.role, device.id])) as Partial<Record<TemplateRole, string>>),
  (made) => `${made.length === 1 ? 'Its file was' : `${made.length} files were`} made from the team's template for zone ${p?.zone}`,
  { errorInDialog: true });
  const reason = !p ? 'Loading…'
    : !p.zone ? "Set the system's zone first."
    : needsSystem ? 'Set the B number (e.g. B007) first: its file depends on it.'
    : templates.data && missingTemplates.length ? `No team template yet for: ${missingTemplates.map((t) => t.label).join(', ')}.`
    : null;
  const where = p ? `zone ${p.zone ?? '?'}${mine.some((t) => t.system) && p.system_id ? `, ${p.system_id}` : ''}` : '';
  const zoneMissing = !!p && (!p.zone || needsSystem);
  const templatesMissing = !!p && !zoneMissing && !!templates.data && missingTemplates.length > 0;
  return (
    <Stack gap={6} align="flex-start">
      {mine.length > 0 && (
        <Group gap="xs" align="flex-start">
          <ReasonButton size={compact ? 'xs' : 'sm'} leftSection={<IconFileCode size={14} />} disabled={!!reason}
            reason={reason === 'Loading…' ? null : reason} loading={generate.isPending}
            onClick={() => generate.mutate(undefined, { onSuccess: (made) => {
              void qc.invalidateQueries({ queryKey: ['configs', device.id] });
              onMade?.(made);
            } })}>Generate from the team&apos;s template{p?.zone ? ` (${where})` : ''}</ReasonButton>
          {!generateOnly && <ImportFileButton device={device} size={compact ? 'xs' : 'sm'} onImported={onMade} />}
        </Group>
      )}
      {zoneMissing && (zoneHere
        ? <Text size="xs" c="dimmed">Set it at the top of this step (Zone, System).</Text>
        : compact
          ? <Anchor component={Link} to={paths.stage(device.project_id, 0)} size="xs">Set it in Stage a system, step 1</Anchor>
          : <ZoneField project={p!} />)}
      {templatesMissing && <Anchor component={Link} to={paths.settings('templates')} size="xs">Import the team&apos;s template in Settings → Templates</Anchor>}
      {mine.length === 0 && !generateOnly && <ImportFileButton device={device} size={compact ? 'xs' : 'sm'} onImported={onMade} />}
      <DialogError error={generate.error} />
      {mine.length === 0 && !compact && <Text size="xs" c="dimmed">The file is loaded exactly as written; UNDM checks it when it is imported.</Text>}
    </Stack>
  );
}
