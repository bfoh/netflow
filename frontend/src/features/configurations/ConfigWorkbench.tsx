import { ActionIcon, Anchor, Badge, Button, Card, Code, CopyButton, Group, List, Select, SimpleGrid, Stack, Table, Text, Title } from '@mantine/core';
import { Tag } from '../../components/Badges';
import { IconCopy, IconDownload, IconRocket, IconWand } from '@tabler/icons-react';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router';

import { DiffView } from '../../components/DiffView';
import { Hint } from '../../components/Hint';
import { Notice } from '../../components/Notice';
import { QueryState } from '../../components/Page';
import { downloadText, fmtDate } from '../../services/format';
import { useAction, useConfig, useConfigDiff, useConfigs } from '../../hooks/queries';
import { api } from '../../services/api';
import type { ConfigInspection, ConfigVersion, Device, GeneratedFile, Issue } from '../../types/api';
import { ReasonButton } from '../../components/ReasonButton';
import { showError, showSuccess } from '../../services/notify';
import { FileSource, ImportFileButton } from '../files/FileSource';
import { fileCaution, fileLabel, fileOrigin, fromTeamTemplate, isTeamModel } from '../files/fileWords';
import { platformLabel } from '../../services/labels';
import { ScfDownload } from '../files/ScfDownload';
import { handedOutUrl, stagedByHand } from '../files/fileWords';
import { paths } from '../../paths';

const label = (v: ConfigVersion) => fileLabel(v);

/** What the device's driver worked out about an imported file, offline. */
function FileReport({ report }: { report: ConfigInspection }) {
  const blocked = report.problems.length > 0 || !!report.blocked_reason;
  return (
    <Notice kind={blocked ? 'error' : 'settled'} compact mb="xs" title={report.summary}
      details={report.notes.length > 0 ? <List size="xs" spacing={2}>{report.notes.map((n) => <List.Item key={n}>{n}</List.Item>)}</List> : undefined}>
      {report.apply_mode && (
        <Text size="xs" mb={4}>
          {report.apply_mode === 'replace'
            ? 'Loaded as a whole (complete file); never sent line by line.'
            : 'A list of changes (additions): it changes what it names and leaves the rest alone.'}
        </Text>
      )}
      {report.blocked_reason && <Text size="xs" fw={600} mb={4}>Cannot be applied yet: {report.blocked_reason}</Text>}
      {report.problems.length > 0 && (
        <>
          <Text size="xs" fw={600}>Problems found in the file:</Text>
          <List size="xs" mb={4}>{report.problems.map((p) => <List.Item key={p}>{p}</List.Item>)}</List>
        </>
      )}
    </Notice>
  );
}

/** Where in the Intended settings a check refers to, in words: "interfaces[0].address" → "interfaces 1, address" (D-142). */
function settingWords(path: string): string {
  return path.replace(/\[(\d+)\]/g, (_, n: string) => ` ${Number(n) + 1}`).split('.').join(', ').replaceAll('_', ' ');
}

/** Generate, preview, validate and compare configuration versions for one device. */
export function ConfigWorkbench({ device, initialVersion = null }: { device: Device; initialVersion?: string | null }) {
  const versions = useConfigs(device.id);
  const [issues, setIssues] = useState<Issue[] | null>(null);
  const [selected, setSelected] = useState<string | null>(initialVersion);
  const navigate = useNavigate();
  const [compareTo, setCompareTo] = useState<string | null>(null);
  const list = versions.data ?? [];
  const current = selected ?? list[0]?.id ?? null;
  const shown = useConfig(current);
  const diff = useConfigDiff(compareTo, current);

  const generate = useAction(() => api.generateConfig(device.id), undefined);
  const run = () => generate.mutate(undefined, { onSuccess: (r) => {
    setIssues(r.issues);
    if (r.version) { setSelected(r.version.id); showSuccess('File made from its Intended settings'); } else showError('Its Intended settings have errors: nothing was made (see below)');
  } });
  // The team's devices get their files from the team's templates or by import (D-139);
  // other models can also have one made from their Intended settings.
  const team = isTeamModel(device);
  const byHand = stagedByHand(device);
  const made = (m: GeneratedFile[] | ConfigVersion) => {
    setIssues(null);
    const id = Array.isArray(m) ? m[m.length - 1]?.version_id : m.id;
    if (id) setSelected(id);
  };

  return (
    <Stack>
      {team ? <FileSource device={device} onMade={made} /> : (
        <Group align="flex-start">
          <ReasonButton leftSection={<IconWand size={16} />} onClick={run} loading={generate.isPending} disabled={!device.intent}
            reason={device.intent ? null : 'Fill in its Intended settings first (the tab above).'}>Make from its Intended settings</ReasonButton>
          <ImportFileButton device={device} onImported={made} />
          {!device.intent && <Anchor component={Link} to={paths.device(device.id, 'intent')} size="sm" mt={6}>Open Intended settings</Anchor>}
        </Group>
      )}
      {issues && issues.length > 0 && (
        <Notice kind={issues.some((i) => i.severity === 'error') ? 'error' : 'caution'} title="Validation results">
          <List size="sm">{issues.map((i, n) => <List.Item key={n}><b>{i.severity === 'error' ? 'Error' : 'Warning'}</b>{i.path ? ` (${settingWords(i.path)})` : ''}: {i.message}</List.Item>)}</List>
        </Notice>
      )}
      {issues && issues.length === 0 && <Notice kind="success" title="Validation passed">No errors or warnings.</Notice>}
      <QueryState isLoading={versions.isLoading} error={versions.error} />
      {list.length === 0 ? <Text c="dimmed" size="sm">No file yet: {team ? 'generate it from the team\'s template or import one' : 'import one, or make one from its Intended settings'} (above).</Text> : (
        <SimpleGrid cols={{ base: 1, lg: 2 }}>
          <Card withBorder>
            <Group justify="space-between" mb="xs">
              <Title order={2}>Preview</Title>
              <Select size="xs" w={300} aria-label="File shown" data={list.map((v) => ({ value: v.id, label: label(v) }))} value={current} onChange={setSelected} />
            </Group>
            {shown.data && (
              <>
                <Group gap="xs" mb="xs">
                  <Badge variant="light" tt="none">{fileOrigin(shown.data)}</Badge>
                  {shown.data.platform && <Tag tone="neutral">{platformLabel(shown.data.platform)}{shown.data.template_version ? ` · template ${shown.data.template_version}` : ''}</Tag>}
                  {fileCaution(shown.data) && <Tag tone="warning">{fileCaution(shown.data)}</Tag>}
                </Group>
                {shown.data.kind === 'imported' && !fromTeamTemplate(shown.data) && (
                  <Hint mb="xs">Imported from <b>{shown.data.reference}</b>: sent exactly as written, not checked against the
                    device's settings. Compare it with the latest backup before making a plan.</Hint>
                )}
                {shown.data.inspection && <FileReport report={shown.data.inspection} />}
                {(shown.data.kind === 'generated' || shown.data.kind === 'imported') && (() => {
                  const report = shown.data.inspection;
                  const blocked = !!report && (report.problems.length > 0 || !!report.blocked_reason);
                  return (
                    <Group gap="xs" mb="xs" wrap="nowrap" align="flex-start">
                      <ReasonButton reason="This file cannot be applied as it is (see above)." size="xs" leftSection={<IconRocket size={14} />} disabled={blocked}
                        onClick={() => void navigate(team ? paths.reload(device.id, shown.data!.id)
                          : paths.planNew({ system: device.project_id, devices: device.id, version: shown.data!.id }))}>
                        Make a plan with this file…
                      </ReasonButton>
                      {!blocked && <Text size="xs" c="dimmed">Opens a new plan with this file chosen. Nothing is sent to the device until the plan is checked, approved and run.</Text>}
                    </Group>
                  );
                })()}
                {shown.data.verification === 'docs_reviewed_not_lab_verified' && (
                  <Hint mb="xs">Generated from a template that follows public vendor documentation; not yet verified on lab equipment.</Hint>
                )}
                <Code block mah={420} style={{ overflow: 'auto', fontSize: 12 }}>{shown.data.text}</Code>
                <Group gap="xs" mt="xs">
                  <CopyButton value={shown.data.text ?? ''}>
                    {({ copied, copy }) => <Button size="xs" variant="default" leftSection={<IconCopy size={14} />} onClick={copy}>{copied ? 'Copied' : 'Copy'}</Button>}
                  </CopyButton>
                  {/* A hand-staged device (the BBU) gets its file as the portal takes it: byte for byte, its own name (D-143). */}
                  {byHand && shown.data.kind !== 'backup'
                    ? <ScfDownload device={device} version={shown.data} name={false} />
                    : <Button size="xs" variant="default" leftSection={<IconDownload size={14} />}
                      onClick={() => downloadText(`${device.name}-${shown.data!.kind}-${shown.data!.sha256.slice(0, 8)}.txt`, shown.data!.text ?? '')}>Download</Button>}
                </Group>
              </>
            )}
          </Card>
          <Card withBorder>
            <Group justify="space-between" mb="xs">
              <Title order={2}>Compare</Title>
              <Select size="xs" w={300} clearable placeholder="Compare with…" aria-label="Compare with another file"
                data={list.filter((v) => v.id !== current).map((v) => ({ value: v.id, label: label(v) }))} value={compareTo} onChange={setCompareTo} />
            </Group>
            {compareTo && diff.data ? <><Text size="sm" mb="xs">+{diff.data.added} / −{diff.data.removed} lines</Text><DiffView diff={diff.data.unified} /></>
              : <Text size="sm" c="dimmed">Select an older version or a backup to see what changes.</Text>}
          </Card>
        </SimpleGrid>
      )}
      {list.length > 0 && (
        <Card withBorder padding={0}>
          <Table.ScrollContainer minWidth={560}>
            <Table aria-label="Files of this device" verticalSpacing={6} horizontalSpacing="md">
              <Table.Thead><Table.Tr><Table.Th>Created</Table.Th><Table.Th>Where it came from</Table.Th><Table.Th>By</Table.Th><Table.Th>From</Table.Th><Table.Th /></Table.Tr></Table.Thead>
              <Table.Tbody>
                {list.map((v) => (
                  <Table.Tr key={v.id} onClick={() => setSelected(v.id)} tabIndex={0} aria-current={v.id === current ? 'true' : undefined}
                    title={`SHA-256 ${v.sha256}`}
                    onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setSelected(v.id); } }} style={{ cursor: 'pointer' }} bg={v.id === current ? 'var(--mantine-primary-color-light)' : undefined}>
                    <Table.Td>{fmtDate(v.created_at)}</Table.Td><Table.Td>{fileOrigin(v)}</Table.Td>
                    <Table.Td>{v.created_by}</Table.Td><Table.Td>{v.reference || '—'}</Table.Td>
                    <Table.Td w={40}>
                      {byHand && v.kind !== 'backup'
                        ? <ActionIcon variant="subtle" component="a" href={handedOutUrl(device, v)} download onClick={(e) => e.stopPropagation()}
                          aria-label={`Download ${v.reference || fileOrigin(v)} of ${fmtDate(v.created_at)}`}><IconDownload size={16} /></ActionIcon>
                        : <ActionIcon variant="subtle" aria-label={`Download ${v.reference || fileOrigin(v)} of ${fmtDate(v.created_at)}`}
                          onClick={(e) => { e.stopPropagation(); void api.config(v.id).then((full) =>
                            downloadText(`${device.name}-${v.kind}-${v.sha256.slice(0, 8)}.txt`, full.text ?? '')); }}>
                          <IconDownload size={16} /></ActionIcon>}
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        </Card>
      )}
    </Stack>
  );
}
