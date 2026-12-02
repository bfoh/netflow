import { Checkbox, Group, List, Select, Stack, Text } from '@mantine/core';
import { useQueries } from '@tanstack/react-query';
import { useEffect, useState } from 'react';

import { ReasonButton } from '../../components/ReasonButton';
import { SafetyHint } from '../../components/SafetyHint';
import { keys, useAction, useConfig, useConfigs, useLoginDefaults, usePolicy } from '../../hooks/queries';
import { api } from '../../services/api';
import { stateLabel } from '../../services/labels';
import type { ConfigVersion, Device, Via } from '../../types/api';
import { FileSource } from '../files/FileSource';
import { fileLabel } from '../files/fileWords';
import { roleDefaults, ROLES } from '../stage/roles';
import { TEMPLATE_ROLES } from '../stage/zone';
import { FileNeeds } from './ConfigChoice';
import { LiveSiteHint } from './LiveSiteHint';
import { WhereItRuns } from './WhereItRuns';
import { fileProblem, safetyProblem } from './readiness';

/**
 * Base file, then site file, for one FortiGate, as one plan (D-070, D-071): step 1 restores the
 * base file (replace, the unit restarts), step 2 loads the site file (merge) once step 1 has
 * succeeded, so a site file never lands on an earlier site configuration. Used for a new
 * configuration on a configured unit (D-144, `reopen` false: a finished system stays finished)
 * and on New plan (`newUnitOption`: a factory unit's first login first).
 */
export function BaseThenSite({ device, initialVersion = null, reopen, newUnitOption = false, onMade }: {
  device: Device; initialVersion?: string | null; reopen: boolean; newUnitOption?: boolean;
  onMade: (stagingId: string) => void;
}) {
  const configs = useConfigs(device.id);
  const files = (configs.data ?? []).filter((v) => v.kind !== 'backup').slice(0, 20);
  // How each file is loaded comes with its report (the list has none): read each one, shared
  // with the rest of the page.
  const reports = useQueries({ queries: files.map((v) => ({ queryKey: keys.config(v.id), queryFn: () => api.config(v.id) })) });
  const modes = new Map(files.map((v, i) => [v.id, reports[i]?.data?.inspection?.apply_mode ?? null]));
  const modeOf = (v: ConfigVersion) => modes.get(v.id) ?? v.inspection?.apply_mode;
  const read = reports.every((r) => !r.isLoading);
  const [base, setBase] = useState<string | null>(null);
  const [site, setSite] = useState<string | null>(null);
  const [loginAfter, setLoginAfter] = useState<string | null>(null);
  const [secrets, setSecrets] = useState<Record<string, string>>({});
  const [firstLogin, setFirstLogin] = useState(false);
  const [filled, setFilled] = useState(false);
  const [via, setVia] = useState<Via | null>(null);
  const policy = usePolicy();
  const defaults = useLoginDefaults();
  const role = ROLES.find((r) => r.model === device.model && r.steps.includes('base'));
  const preset = role && device.environment !== 'simulated' ? roleDefaults(role, defaults.data) : null;
  const baseReport = useConfig(base).data?.inspection;
  const siteReport = useConfig(site).data?.inspection;

  // Start with the file it was opened with, else the newest file of each kind; the login after
  // loading and the site file's secrets from the logins Settings sets for this model (D-105).
  useEffect(() => {
    if (filled || !configs.data || !read) return;
    const chosen = files.find((v) => v.id === initialVersion);
    setBase((chosen && modeOf(chosen) === 'replace' ? chosen : files.find((v) => modeOf(v) === 'replace'))?.id ?? null);
    setSite((chosen && modeOf(chosen) === 'merge' ? chosen : files.find((v) => modeOf(v) === 'merge'))?.id ?? null);
    if (preset?.loginAfter) setLoginAfter(preset.loginAfter);
    setFilled(true);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filled, configs.data, read, initialVersion, preset?.loginAfter]);
  useEffect(() => {
    const slots = siteReport?.secret_slots ?? [];
    if (!preset?.tunnelKey || slots.length === 0 || Object.keys(secrets).length) return;
    setSecrets(Object.fromEntries(slots.map((s) => [s.slot_id, preset.tunnelKey!])));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [siteReport, preset?.tunnelKey]);

  const options = (mode: string) => {
    const fitting = files.filter((v) => !modeOf(v) || modeOf(v) === mode);
    return (fitting.length ? fitting : files).map((v) => ({ value: v.id, label: fileLabel(v) }));
  };
  const why = !base ? 'Choose the base file (step 1).' : !site ? 'Choose the site file (step 2).'
    : base === site ? 'Step 1 and step 2 need two different files.'
      : fileProblem(device, { versionId: base, report: baseReport, loginAfter })
        ?? fileProblem(device, { versionId: site, report: siteReport })
        ?? safetyProblem([device], policy.data)
        ?? (firstLogin && !device.credential_ref_id
          ? `Choose ${device.name}'s login first (its device page, Overview): the first login sets it.` : null);
  const create = useAction(() => api.createStaging(device.project_id, {
    device_id: device.id, base_version_id: base!, site_version_id: site!,
    credential_after_ref_id: loginAfter,
    secrets: Object.keys(secrets).length ? secrets : undefined,
    first_login: firstLogin, reopen_system: reopen, via,
  }), (p) => `Plan made for ${device.name}: step 1 ${stateLabel(p.steps[0]?.state ?? '').toLowerCase()}`, { errorInDialog: true });

  return (
    <Stack gap="xs" maw={620}>
      <div>
        <Text size="sm" fw={600}>What the plan does</Text>
        <List size="sm" spacing={2} type="ordered">
          {firstLogin && <List.Item>First login: sets its login on the new unit.</List.Item>}
          <List.Item>Restores the base file: its whole configuration is replaced and it restarts.</List.Item>
          <List.Item>Loads the site file, once the base file is back.</List.Item>
        </List>
      </div>
      {newUnitOption && <Checkbox label="New unit: start with the first login" checked={firstLogin}
        onChange={(e) => setFirstLogin(e.currentTarget.checked)}
        description="The unit still has its factory login (admin, no password). Leave it off for a configured unit." />}
      <Select label="Step 1 · base file" placeholder="Choose the base file" data={options('replace')}
        value={base} onChange={(v) => setBase(v)} />
      {base && <FileNeeds projectId={device.project_id} versionId={base} secrets={{}} onSecrets={() => undefined}
        onMode={() => undefined} loginAfter={loginAfter} onLoginAfter={setLoginAfter} device={device} />}
      <Select label="Step 2 · site file" placeholder="Choose the site file" data={options('merge')}
        value={site} onChange={(v) => { setSite(v); setSecrets({}); }} />
      {site && <FileNeeds projectId={device.project_id} versionId={site} secrets={secrets} onSecrets={setSecrets}
        onMode={() => undefined} loginAfter={null} onLoginAfter={() => undefined} />}
      <FileSource device={device} compact onMade={(m) => {
        if (Array.isArray(m)) {
          for (const g of m) {
            const slot = TEMPLATE_ROLES.find((t) => t.role === g.role)?.slot;
            if (slot === 'baseId') setBase(g.version_id);
            if (slot === 'siteId') { setSite(g.version_id); setSecrets({}); }
          }
        } else if (modeOf(m) === 'replace') setBase(m.id);
        else { setSite(m.id); setSecrets({}); }
      }} />
      <WhereItRuns devices={[device]} value={via} onChange={setVia} />
      <LiveSiteHint device={device} via={via} />
      <SafetyHint real={device.environment !== 'simulated'} />
      <Group align="flex-start">
        <ReasonButton disabled={!!why} reason={why} loading={create.isPending}
          onClick={() => create.mutate(undefined, { onSuccess: (p) => onMade(p.staging_id) })}>Make the plan</ReasonButton>
      </Group>
    </Stack>
  );
}
