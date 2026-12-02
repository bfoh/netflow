import { Group, Stack, Text } from '@mantine/core';
import { useState } from 'react';

import { ReasonButton } from '../../components/ReasonButton';
import { SafetyHint } from '../../components/SafetyHint';
import { useAction, useConfig, useLoginDefaults, usePolicy } from '../../hooks/queries';
import { api } from '../../services/api';
import { applyModeLabel, stateLabel } from '../../services/labels';
import type { Device, Via } from '../../types/api';
import { FileSource } from '../files/FileSource';
import { roleDefaults, ROLES } from '../stage/roles';
import { ConfigChoice, FileNeeds } from './ConfigChoice';
import { LiveSiteHint } from './LiveSiteHint';
import { WhereItRuns } from './WhereItRuns';
import { fileProblem, safetyProblem } from './readiness';

/**
 * One new file for one configured device, as one plan (D-144): the Black Box, the 2930F, the
 * modem, or any model that loads a file. The file's kind sets how it is loaded (D-032): a
 * complete file replaces the configuration, a script or the modem's file adds to it.
 */
export function OneFile({ device, initialVersion = null, onMade }: {
  device: Device; initialVersion?: string | null; onMade: (planId: string) => void;
}) {
  const [version, setVersion] = useState<string | null>(initialVersion);
  const [secrets, setSecrets] = useState<Record<string, string>>({});
  const defaults = useLoginDefaults();
  const role = ROLES.find((r) => r.model === device.model);
  const preset = role && device.environment !== 'simulated' ? roleDefaults(role, defaults.data) : null;
  const [loginAfter, setLoginAfter] = useState<string | null>(null);
  const [via, setVia] = useState<Via | null>(null);
  const after = loginAfter ?? preset?.loginAfter ?? null;
  const policy = usePolicy();
  const report = useConfig(version).data?.inspection;
  const mode = report?.apply_mode ?? 'merge';
  const why = fileProblem(device, { versionId: version, report, loginAfter: after }) ?? safetyProblem([device], policy.data);
  const create = useAction(() => api.createDeployment(device.project_id, {
    device_ids: [device.id], dry_run: false, apply_mode: mode,
    config_versions: { [device.id]: version! },
    secrets: Object.keys(secrets).length ? { [device.id]: secrets } : undefined,
    credentials_after: after && mode === 'replace' ? { [device.id]: after } : undefined,
    via,
  }), (d) => `Plan made for ${device.name}: ${stateLabel(d.state).toLowerCase()}`, { errorInDialog: true });

  return (
    <Stack gap="xs" maw={620}>
      <Text size="sm" fw={600}>Its new file</Text>
      <ConfigChoice device={device} value={version} onChange={(v) => { setVersion(v); setSecrets({}); setLoginAfter(null); }} />
      {version && <FileNeeds projectId={device.project_id} versionId={version} secrets={secrets} onSecrets={setSecrets}
        onMode={() => undefined} loginAfter={after} onLoginAfter={setLoginAfter} device={device} />}
      <FileSource device={device} compact onMade={(m) => {
        const made = Array.isArray(m) ? m : [{ version_id: m.id }];
        if (made.length) { setVersion(made[made.length - 1].version_id); setSecrets({}); setLoginAfter(null); }
      }} />
      {report?.apply_mode && <Text size="xs" c="dimmed">It is loaded as {applyModeLabel(report.apply_mode)}.</Text>}
      <WhereItRuns devices={[device]} value={via} onChange={setVia} />
      <LiveSiteHint device={device} via={via} />
      <SafetyHint real={device.environment !== 'simulated'} />
      <Group align="flex-start">
        <ReasonButton disabled={!!why} reason={why} loading={create.isPending}
          onClick={() => create.mutate(undefined, { onSuccess: (d) => onMade(d.id) })}>Make the plan</ReasonButton>
      </Group>
    </Stack>
  );
}
