import { Anchor, Select, Stack, Text } from '@mantine/core';
import { useEffect } from 'react';
import { Link } from 'react-router';

import { InlineStatus } from '../../components/InlineStatus';
import { useConfig, useConfigs } from '../../hooks/queries';
import { paths, type SettingsTab } from '../../paths';
import { applyModeLabel } from '../../services/labels';
import type { Device } from '../../types/api';
import { FileSource } from '../files/FileSource';
import { fileLabel } from '../files/fileWords';
import { LoginSelect } from '../logins/LoginSelect';
import { loginAfterNeeded } from './readiness';


/** Which file a plan loads on one device; starts with the latest made one, else the latest
 *  imported one (what UNDM would take), so its needs are always shown. Without a file, the ways
 *  to get one are right here (D-139). */
export function ConfigChoice({ device, value, onChange }: { device: Device; value: string | null; onChange: (v: string) => void }) {
  const configs = useConfigs(device.id);
  const versions = (configs.data ?? []).filter((v) => v.kind !== 'backup');
  const fallback = versions.find((v) => v.kind === 'generated') ?? versions.find((v) => v.kind === 'imported');
  useEffect(() => { if (!value && fallback) onChange(fallback.id); }, [value, fallback, onChange]);
  if (configs.data && versions.length === 0) {
    return (
      <Stack gap={4}>
        <InlineStatus tone="warning" size="xs">No file yet for {device.name}.</InlineStatus>
        <FileSource device={device} compact onMade={(m) => {
          const made = Array.isArray(m) ? m : [{ version_id: m.id }];
          if (made.length === 1) onChange(made[0].version_id);
        }} />
      </Stack>
    );
  }
  return <Select size="xs" w="100%" maw={320} aria-label={`File for ${device.name}`} placeholder="Choose the file"
    data={versions.map((v) => ({ value: v.id, label: fileLabel(v) }))} value={value}
    onChange={(v) => { if (v) onChange(v); }} allowDeselect={false} />;
}

/**
 * What the chosen file needs: the apply mode its kind requires, and a login for each
 * secret setting (e.g. a tunnel pre-shared key). Values never pass through the browser.
 */
export function FileNeeds({ projectId, versionId, secrets, onSecrets, onMode, loginAfter, onLoginAfter, device }: {
  projectId: string; versionId: string; secrets: Record<string, string>;
  onSecrets: (s: Record<string, string>) => void; onMode: (m: string) => void;
  loginAfter: string | null; onLoginAfter: (v: string | null) => void;
  /** The device the file is for: its own needs (the login after loading) are said here. */
  device?: Device;
}) {
  const version = useConfig(versionId);
  const report = version.data?.inspection;
  const neededLogin = device && report?.apply_mode === 'replace' ? loginAfterNeeded(device) : null;
  const mode = report?.apply_mode;
  useEffect(() => { if (mode) onMode(mode); }, [mode, onMode]);
  if (!report) return null;
  return (
    <Stack gap={4} mt={4}>
      <Text size="xs" c={report.blocked_reason || report.problems.length ? 'red' : 'dimmed'}>
        {report.summary}{mode ? ` → loaded as ${applyModeLabel(mode)}` : ''}{report.blocked_reason ? `. ${report.blocked_reason}` : ''}
      </Text>
      {(report.missing_settings ?? []).map((m) => (
        <InlineStatus key={m.name} tone="warning" size="xs">{m.why}: not set yet.{' '}
          <Anchor component={Link} to={paths.settings((m.tab || 'certificate') as SettingsTab)} size="xs">Set it in {m.where}</Anchor></InlineStatus>
      ))}
      {(report.secret_slots ?? []).map((slot) => (
        <LoginSelect key={slot.slot_id} projectId={projectId} size="xs" maw={320}
          label={`Value for ${slot.setting} (line ${slot.line})`}
          description={secrets[slot.slot_id] ? 'Sent from the login chosen here; never shown or stored with the plan.' : 'Not chosen: the value written in the file is sent.'}
          value={secrets[slot.slot_id] ?? null}
          onChange={(v) => {
            const next = { ...secrets };
            if (v) next[slot.slot_id] = v; else delete next[slot.slot_id];
            onSecrets(next);
          }} />
      ))}
      {report.apply_mode === 'replace' && (
        <LoginSelect projectId={projectId} size="xs" maw={320}
          label={neededLogin ? 'Login after loading' : 'Login after loading (optional)'}
          error={neededLogin && !loginAfter ? 'Not chosen yet' : undefined}
          description={neededLogin
            ? `Needed: ${neededLogin}.`
            : loginAfter
              ? 'UNDM logs in with this after the restart and keeps it for the device.'
              : 'Choose it if the file changes the login; leave it empty when the device already uses the login its file sets.'}
          placeholder={neededLogin ? 'Choose the login' : 'Same login as now'}
          value={loginAfter} onChange={onLoginAfter} />
      )}
    </Stack>
  );
}
