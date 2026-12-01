import { Anchor, Card, Group, Select, Stack, Text, Title } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import type { ReactNode } from 'react';
import { Link } from 'react-router';

import { EnvironmentBadge } from '../../components/Badges';
import { DialogError } from '../../components/ConfirmDialog';
import { useAction, useConfigs, useDeviceModels, useLoginDefaults } from '../../hooks/queries';
import { paths } from '../../paths';
import { api } from '../../services/api';
import type { ConfigVersion, Device, GeneratedFile } from '../../types/api';
import { fmtDate } from '../../services/format';
import { FileSource } from '../files/FileSource';
import { ScfDownload } from '../files/ScfDownload';
import { fileOrigin } from '../files/fileWords';
import { TEMPLATE_ROLES } from './zone';
import { LoginSelect } from '../logins/LoginSelect';
import { deviceInputFor, type Role, type RoleKey, roleName, ROLES } from './roles';
import { ReasonButton } from '../../components/ReasonButton';

/** Which login a device of each role uses at the start of its plan, with the places named as links. */
function loginHint(key: RoleKey, projectId: string): ReactNode {
  const logins = <Anchor component={Link} to={paths.settings('logins')} size="xs">Settings → Logins</Anchor>;
  const step2 = <Anchor component={Link} to={paths.stage(projectId, 1)} size="xs">step 2</Anchor>;
  const aruba = <>The approved login. Preconfigured switch: the console setup erases it first with its current login (add that
    login too, in {logins}).</>;
  return {
    firewall: 'The approved login. On a new unit, the first login step sets it.',
    blackbox: <>New unit: admin with no password. In {step2} choose the approved login as “Login after loading”.</>,
    aruba_a: aruba,
    aruba_b: aruba,
    modem: 'The approved login, user name admin: its first access gives the modem this password. The modem refuses a password it finds too simple.',
    bbu: 'No login in UNDM: UNDM never logs in to the BBU. Its portal login is typed by the person in the browser.',
  }[key];
}

/** One role of Stage a system step 1: its device and login, or one button that adds it with
 *  the bench defaults (D-121). */
export function RoleCard({ role, device, projectId, systemName, simulated, devices = [], onFiles }: {
  role: Role; device?: Device; projectId: string; systemName: string; simulated: boolean;
  /** Every device of the system: the two 2930F choose which one plays this role (D-140). */
  devices?: Device[];
  /** A file made or imported on this card, chosen for step 2. */
  onFiles?: (made: GeneratedFile[] | ConfigVersion) => void;
}) {
  const models = useDeviceModels();
  const defaults = useLoginDefaults();
  const model = models.data?.find((m) => m.model_id === role.modelId);
  const add = useAction(() => api.createDevice(projectId, deviceInputFor(role, { systemName, model, simulated, defaults: defaults.data })),
    `${role.title} added`, { errorInDialog: true });
  const setLogin = useAction((ref: string | null) => api.updateDevice(device!.id, { credential_ref_id: ref }), 'Login chosen');
  // Which device plays this role, where the model has more than one (the two 2930F, D-140): the
  // one chosen gets this role, the one it replaces gets the model's other role.
  const sameModel = devices.filter((d) => d.model === role.model);
  const otherRole = ROLES.find((r) => r.model === role.model && r.key !== role.key);
  const choose = useAction(async (id: string) => {
    await api.updateDevice(id, { role: role.title });
    if (device && device.id !== id && otherRole) await api.updateDevice(device.id, { role: otherRole.title });
  }, (_r) => `${roleName(role)} chosen`, { errorInDialog: true });
  const files = useConfigs(device?.id ?? '');
  const latest = (files.data ?? []).find((v) => v.kind !== 'backup');
  const team = TEMPLATE_ROLES.filter((t) => t.wizardRole === role.key);
  const where = device?.management_address
    || (role.consoleCable ? `console cable${device?.console_port ? ` · ${device.console_port}` : ' only'}` : '');
  return (
    <Card>
      <Group justify="space-between" wrap="nowrap" mb={4}>
        <Title order={2}>{roleName(role)}</Title>
        {device && <EnvironmentBadge env={device.environment} />}
      </Group>
      <Text size="xs" c="dimmed" mb="xs">{role.hint}</Text>
      {device ? (
        <Stack gap={6}>
          {sameModel.length > 1 ? (
            <Select label="Which device" size="sm" maw={420} allowDeselect={false}
              description={`The device that is the ${role.teamName ?? role.title}${otherRole ? `; the other one becomes the ${otherRole.teamName ?? otherRole.title}` : ''}.`}
              data={sameModel.map((d) => ({ value: d.id, label: `${d.name}${d.management_address ? ` · ${d.management_address}` : ''}` }))}
              value={device.id} onChange={(v) => { if (v && v !== device.id) choose.mutate(v); }} />
          ) : null}
          <Group gap="xs">
            <Anchor component={Link} to={paths.device(device.id)} fw={600} size="sm">{device.name}</Anchor>
            {where && <Text size="sm" ff="monospace" c="dimmed">{where}</Text>}
          </Group>
          <DialogError error={choose.error} />
          {role.guided
            ? <Text size="xs" c="dimmed">{loginHint(role.key, projectId)}</Text>
            : <LoginSelect projectId={projectId} maw={420} description={loginHint(role.key, projectId)}
              value={device.credential_ref_id} onChange={(v) => setLogin.mutate(v)} />}
          {team.length > 0 && (
            // Its file, made right here from the team's template (D-140), or imported.
            <Stack gap={4} mt={4}>
              <Text size="sm" fw={600}>Its file{team.length > 1 ? 's' : ''} <Text span size="xs" c="dimmed" fw={400}>
                ({team.map((t) => t.label).join(' and ')})</Text></Text>
              {latest
                ? <Text size="xs">{latest.reference || 'file'} · {fileOrigin(latest)} · {fmtDate(latest.created_at)}</Text>
                : files.data && <Text size="xs" c="dimmed">No file yet.</Text>}
              {/* Loaded by a person in its portal, outside UNDM (D-143): the file to take there. */}
              {latest && role.guided && <ScfDownload device={device} version={latest} name={false} />}
              <FileSource device={device} compact zoneHere onMade={onFiles} />
            </Stack>
          )}
        </Stack>
      ) : (
        <Stack gap={6}>
          <Text size="sm">Not in this system yet.</Text>
          <DialogError error={add.error} />
          <Group align="flex-start"><ReasonButton reason={models.isLoading ? null : 'This model is not in the model list.'} size="xs" variant="default" leftSection={<IconPlus size={14} />} loading={add.isPending} disabled={!model}
            onClick={() => add.mutate(undefined)}>Add it ({role.address || 'console cable only'})</ReasonButton></Group>
        </Stack>
      )}
    </Card>
  );
}
