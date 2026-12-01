import { Anchor, Button, Card, Checkbox, Group, Stack, Text, Title } from '@mantine/core';
import { IconCircleCheck, IconCircleDashed } from '@tabler/icons-react';
import type { ReactNode } from 'react';
import { Link } from 'react-router';

import { Tag } from '../../components/Badges';
import { DialogError } from '../../components/ConfirmDialog';
import { Notice } from '../../components/Notice';
import { useAction, usePolicy } from '../../hooks/queries';
import { api } from '../../services/api';
import { fmtDate } from '../../services/format';
import type { Device, Project } from '../../types/api';
import { DownloadBackupsButton } from '../systems/SystemPackage';
import type { Ticks } from './finishTicks';
import { portOff, type Role } from './roles';
import { paths } from '../../paths';
import { ReasonButton } from '../../components/ReasonButton';

function Item({ done, title, children, manual, onTick }: {
  done: boolean; title: string; children?: ReactNode; manual?: boolean; onTick?: (v: boolean) => void;
}) {
  return (
    <Group align="flex-start" wrap="nowrap" gap="sm">
      {manual
        ? <Checkbox mt={2} checked={done} onChange={(e) => onTick?.(e.currentTarget.checked)} aria-label={title} />
        : done ? <IconCircleCheck size={20} color="var(--mantine-color-teal-text)" aria-label="done" />
          : <IconCircleDashed size={20} color="var(--mantine-color-dimmed)" aria-label="to do" />}
      <div style={{ flex: 1 }}>
        <Text size="sm" fw={600}>{title}</Text>
        {children && <Text size="xs" c="dimmed" component="div">{children}</Text>}
      </div>
    </Group>
  );
}

/** The end of staging a system (D-108): a checklist, then Finish staging, recorded by UNDM. */
export function FinishChecklist({ project, rows, allStaged, licenseLoaded, ticks, onTicks }: {
  project: Project; rows: { role: Role; device: Device }[]; allStaged: boolean; licenseLoaded: boolean;
  ticks: Ticks; onTicks: (t: Ticks) => void;
}) {
  const policy = usePolicy();
  const off = rows.filter(({ device }) => portOff(device));
  const hasFirewall = rows.some(({ role }) => role.key === 'firewall');
  const safetyOff = !!policy.data && !policy.data.enable_real_device_writes && !policy.data.enable_real_device_firmware;
  const lockedOn = !!policy.data && (policy.data.locked ?? []).some((k) => k === 'enable_real_device_writes' || k === 'enable_real_device_firmware');
  // Not a Test: switched on again it answers at the address the other switch now has (D-107).
  const clear = useAction((id: string) => api.clearPortOff(id), 'Noted: its port is on again');
  const safety = useAction(() => api.changePolicy({ enable_real_device_writes: false, enable_real_device_firmware: false }),
    'Safety switches turned off');
  // Staging alone switches the second-approver rule off for one approval (D-121); it must be on
  // again at the end, unless the start-up file fixes it.
  const secondOn = !!policy.data && (policy.data.firmware_require_separate_approver
    || (policy.data.locked ?? []).includes('firmware_require_separate_approver'));
  const putBack = useAction(() => api.changePolicy({ firmware_require_separate_approver: true }),
    'A second person approves firmware plans again');
  const finish = useAction(() => api.finishStaging(project.id, rows.map(({ device }) => device.id)),
    'Staging of this system is finished', { errorInDialog: true });
  const reopen = useAction(() => api.reopenStaging(project.id), 'Staging reopened');
  const tick = (part: Ticks) => onTicks({ ...ticks, ...part });
  const ready = allStaged && off.length === 0 && (!hasFirewall || licenseLoaded || !!ticks.license) && !!ticks.report
    && !!ticks.backups && safetyOff && secondOn && !!ticks.powered;

  if (project.staged_at) {
    return (
      <Notice kind="success" title={`Staging finished · ${fmtDate(project.staged_at)}${project.staged_by ? ` by ${project.staged_by}` : ''}`}
        action={<Group gap="xs">
          <Button size="xs" component={Link} to={paths.system(project.id, 'network')}>In the network…</Button>
          <Button size="xs" variant="default" loading={reopen.isPending} onClick={() => reopen.mutate(undefined)}>Reopen</Button>
        </Group>}>
        This system is done. A new staging plan on one of its devices reopens it by itself. Next: its In the network tab. UNDM fills
        in each device's network address from its file and then reaches each device there, through the BFW, as well as at its
        bench address.
      </Notice>
    );
  }
  return (
    <Card withBorder>
      <Group justify="space-between" mb="sm">
        <Title order={2}>Finish staging</Title>
        <Tag tone={ready ? 'success' : 'neutral'}>{ready ? 'ready to finish' : 'to do'}</Tag>
      </Group>
      <Stack gap="sm">
        <Item done={allStaged} title="Every device is staged">
          {allStaged ? 'The latest staging plan of each device succeeded.'
            : <>Still to do in <Anchor component={Link} to={paths.stage(project.id, 3)} size="sm">step 4 (Run)</Anchor>.</>}
        </Item>
        <Item done={off.length === 0} title="Every switch answers at its own address">
          {off.length === 0 ? 'No device is left with its port off.' : off.map(({ device }) => {
            const now = rows.find(({ device: d }) => d.id !== device.id && d.management_address === device.management_address);
            return (
              <Group key={device.id} gap="xs" mt={2}>
                <span>Switch <b>{device.name}</b> off and on, unplugged from the bench switch
                  {now ? <> ({now.device.name} now uses {device.management_address})</> : null}: port {portOff(device)} is on again
                  after that. Then press</span>
                <Button size="compact-xs" variant="light" loading={clear.isPending && clear.variables === device.id}
                  onClick={() => clear.mutate(device.id)}>It was switched off and on</Button>
                <span>If the port stays off after the restart, its configuration was saved in between: on its console{' '}
                  <code>configure</code>, <code>interface {portOff(device)} enable</code>, <code>write memory</code>.</span>
              </Group>
            );
          })}
        </Item>
        {hasFirewall && (
          licenseLoaded ? (
            <Item done title="FortiGate license loaded">Loaded by the last step of its staging plan.</Item>
          ) : (
            <Item manual done={!!ticks.license} onTick={(v) => tick({ license: v })} title="FortiGate license: loaded, or later">
              Not loaded by the staging plan. When the file arrives, load it from the menu (⋯ → Load license…) on
              the <Anchor component={Link} to={paths.device(rows.find(({ role }) => role.key === 'firewall')!.device.id)} size="sm">FortiGate's
              device page</Anchor>, also after staging is finished. Tick this if it is loaded, not needed, or will be loaded later.
            </Item>
          )
        )}
        <Item manual done={!!ticks.report} onTick={(v) => tick({ report: v })} title="Report saved">
          Print or Save as HTML (above) ticks this.
        </Item>
        <Item manual done={!!ticks.backups} onTick={(v) => tick({ backups: v })} title="Backups downloaded">
          <Group gap="xs" mt={2}><span>One zip for the system:</span>
            <DownloadBackupsButton projectId={project.id} onDownloaded={() => tick({ backups: true })} /></Group>
        </Item>
        <Item done={safetyOff} title="Safety switches off">
          {safetyOff ? 'Real-device and firmware changes are off.' : lockedOn
            ? <>They are fixed on when UNDM starts: <Anchor component={Link} to={paths.settings('safety')} size="xs">Settings → Safety</Anchor> shows
              the lines to delete, then restart UNDM.</>
            : <Group gap="xs" mt={2}><span>Real-device or firmware changes are still on.</span>
              <Button size="compact-xs" variant="light" loading={safety.isPending} onClick={() => safety.mutate(undefined)}>Turn them off</Button>
              <Anchor component={Link} to={paths.settings('safety')} size="xs">Settings → Safety</Anchor></Group>}
        </Item>
        <Item done={secondOn} title="A second person approves firmware plans">
          {secondOn ? 'The rule is on, as it should be.' : (
            <Group gap="xs" mt={2}><span>The rule is off (staging alone switches it off for one approval only).</span>
              <Button size="compact-xs" variant="light" loading={putBack.isPending} onClick={() => putBack.mutate(undefined)}>Put it back on</Button></Group>
          )}
        </Item>
        <Item manual done={!!ticks.powered} onTick={(v) => tick({ powered: v })} title="Devices powered off and labelled" />
        <DialogError error={finish.error} />
        <Group align="flex-start" justify="flex-end">
          <ReasonButton reason="Complete every item above first." disabled={!ready} loading={finish.isPending} onClick={() => finish.mutate(undefined)}>Finish staging</ReasonButton>
        </Group>
      </Stack>
    </Card>
  );
}
