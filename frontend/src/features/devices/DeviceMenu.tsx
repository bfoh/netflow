import { ActionIcon, Button, FileInput, Group, Menu, Modal, Stack, Table, Text } from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import {
  IconCertificate, IconClipboard, IconDots, IconDownload, IconExternalLink, IconFileText, IconInfoCircle, IconListSearch, IconPlugConnected,
  IconPower, IconRocket, IconShieldX, IconTerminal, IconTerminal2, IconTrash, IconWaveSine, IconWorld, IconEdit } from '@tabler/icons-react';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router';

import { DialogError } from '../../components/ConfirmDialog';
import { Notice } from '../../components/Notice';
import { useAction, useConfigs, usePolicy } from '../../hooks/queries';
import { useConfirm } from '../../hooks/useConfirm';
import { handedOutUrl, latestFile, stagedByHand } from '../files/fileWords';
import { SafetyHint } from '../../components/SafetyHint';
import { api, sshOpened } from '../../services/api';
import { fmtDate } from '../../services/format';
import { factLabel, MAIN_FACTS } from '../../services/labels';
import { reportResult, showSuccess } from '../../services/notify';
import type { Device, Via } from '../../types/api';
import { paths } from '../../paths';
import { connectionOf, waysOf } from './connection';
import { ConsoleWindowDialog } from './ConsoleWindowDialog';
import { ServicesDialog } from './ServicesDialog';
import { WhereItRuns } from '../plans/WhereItRuns';
import { ROLES } from '../stage/roles';
import { ReasonMenuItem } from '../../components/ReasonMenuItem';
import { ReasonButton } from '../../components/ReasonButton';

const can = (d: Device, c: string) => d.capabilities.includes(c);

/** The SCF of a device staged by hand in its portal (the BBU, D-143), for taking to the portal.
 *  Mounted only while the menu is open, so its files are read then. */
function ScfMenuItem({ device }: { device: Device }) {
  const files = useConfigs(device.id);
  const scf = latestFile(files.data);
  return scf
    ? <Menu.Item component="a" href={handedOutUrl(device, scf)} download leftSection={<IconDownload size={14} />}>Download its SCF</Menu.Item>
    : <ReasonMenuItem disabled leftSection={<IconDownload size={14} />}
      reason={files.isLoading ? 'Looking for it…' : 'No SCF yet: make it on its Files tab or in Stage a system.'}>Download its SCF</ReasonMenuItem>;
}

/**
 * One menu for a device, everywhere it is listed (D-099): the "⋯" button, and a right-click
 * on its row (`openDeviceMenu`). Read-only items run at once; a restart is a plan
 * (preview, approval, run) like every other change.
 */
export function DeviceMenu({ device, onDelete, onEdit, size = 'md' }: {
  device: Device; onDelete?: () => void; onEdit?: () => void; size?: 'md' | 'lg';
}) {
  const navigate = useNavigate();
  const real = device.environment !== 'simulated';
  // UNDM reaches it at its network address or its bench address, the first that answers (D-135); the
  // menu shows the one that answered last, else the first it tries. Nothing is sent to show it.
  const conn = connectionOf(device);
  const address = conn.address;
  const ways = waysOf(device).filter((w) => w.address && !w.problem);
  const [info, setInfo] = useState<Device | null>(null);
  const [restartOpen, restart] = useDisclosure();
  // Its web page's certificate as first seen, kept for an upload through it (D-150).
  const webPin = (device.observed_facts as Record<string, unknown> | null)?.web_certificate_sha256;
  const forgetPin = useAction(() => api.forgetWebCertificate(device.id),
    `${device.name}: its web certificate is forgotten; the next upload keeps the one it shows then.`);
  const [ask, confirmDialog] = useConfirm();
  // A restart or license plan of a real device needs Real-device changes: said, and turned on, in the dialog (D-142).
  const policy = usePolicy();
  const writesOff = real && !!policy.data && !policy.data.enable_real_device_writes;
  const safetyWhy = writesOff ? 'Real-device changes are off: turn them on first (above).' : null;
  const [licenseOpen, license] = useDisclosure();
  const [licenseFile, setLicenseFile] = useState<File | null>(null);
  const [licenseVia, setLicenseVia] = useState<Via | null>(null);

  // Green only when it worked; red with the reason and what to do otherwise (D-139).
  const run = useAction(({ op }: { op: string }) => api.runOperation(device.id, op), undefined);
  const runOp = (op: string) => run.mutate({ op }, { onSuccess: (r) => reportResult(device.name, r,
    op === 'backup_configuration' ? `${device.name}: backed up. The backup is on its device page, Files tab.` : undefined) });
  const check = useAction(async () => {
    const r = await api.runOperation(device.id, 'get_facts');
    if (r.status !== 'success') throw new Error(r.message);
    return api.device(device.id);
  }, undefined);
  const ssh = useAction(() => api.openSsh(device.id), (r) => sshOpened(device.name, r.address));
  // Its own driver reaches it over its console only (the modem): console setup, a terminal on its console
  // port (D-118); in the network it may also answer over SSH at its network address.
  const consoleOnly = can(device, 'supports_serial_console') && !can(device, 'supports_ssh');
  // A model Stage a system stages: its console setup and its plan are made there, one way
  // for each task (D-141). Other devices keep the console tool and New plan.
  const staged = ROLES.some((r) => r.model === device.model);
  const hasSsh = ways.some((w) => w.capabilities.includes('supports_ssh'));
  const [consoleOpen, consoleWindow] = useDisclosure();
  const [servicesOpen, servicesWindow] = useDisclosure();
  const makeRestart = useAction(() => api.restartPlan(device.id), undefined, { errorInDialog: true });
  const makeLicense = useAction(async () => {
    const stored = await api.uploadLicense(device.id, licenseFile!);
    return api.licensePlan(device.id, stored.id, licenseVia);
  }, undefined, { errorInDialog: true });


  return (
    <>
      {/* Fits the window (D-145): when it fits on neither side it opens on the side with more room
          (Mantine's default keeps it below), its height is capped to the space there and it
          scrolls inside itself. */}
      <Menu position="bottom-end" withinPortal
        middlewares={{ flip: { fallbackStrategy: 'bestFit' }, shift: true, size: { padding: 8 } }}>
        <Menu.Target><ActionIcon variant={size === 'lg' ? 'default' : 'subtle'} size={size === 'lg' ? 'lg' : 'md'}
          aria-label={`Actions for ${device.name}`} data-device-menu=""><IconDots size={size === 'lg' ? 18 : 16} /></ActionIcon></Menu.Target>
        <Menu.Dropdown style={{ overflowY: 'auto' }} data-device-menu-dropdown="">
          <Menu.Label>{device.name}</Menu.Label>
          {device.network_address && <Menu.Label>Network {device.network_address} · bench {device.management_address || 'console cable'}</Menu.Label>}
          {real && hasSsh && address && <Menu.Item leftSection={<IconTerminal size={14} />} onClick={() => ssh.mutate(undefined)}>Open SSH window</Menu.Item>}
          {real && <Menu.Item leftSection={<IconTerminal2 size={14} />} onClick={consoleWindow.open}>Open console window…</Menu.Item>}
          {real && address && <Menu.Item leftSection={<IconWorld size={14} />} component="a" href={`https://${address}`} target="_blank"
            rel="noreferrer" rightSection={<IconExternalLink size={12} />}>Open web page</Menu.Item>}
          <Menu.Divider />
          <Menu.Item leftSection={<IconInfoCircle size={14} />} onClick={() => check.mutate(undefined, { onSuccess: setInfo })}>Read information</Menu.Item>
          <Menu.Item leftSection={<IconPlugConnected size={14} />} onClick={() => runOp('check_reachability')}>Test connection</Menu.Item>
          {can(device, 'supports_service_discovery') && <Menu.Item leftSection={<IconListSearch size={14} />} onClick={servicesWindow.open}>
            Find its management services…</Menu.Item>}
          <Menu.Item component={Link} to={paths.device(device.id, 'troubleshoot')} leftSection={<IconWaveSine size={14} />}>Ping and traceroute…</Menu.Item>
          <Menu.Item leftSection={<IconFileText size={14} />} onClick={() => runOp('backup_configuration')}>Back up now</Menu.Item>
          {typeof webPin === 'string' && <Menu.Item leftSection={<IconShieldX size={14} />} onClick={() => ask({
            title: `Forget ${device.name}'s web certificate?`, confirmLabel: 'Forget it', color: 'orange',
            message: <Text size="sm">UNDM sends files through this switch's web page only to the certificate it saw first
              ({webPin.slice(0, 16)}…). Forget it only if the unit was replaced or its certificate renewed: the next upload
              keeps the one it shows then.</Text>,
            onConfirm: () => forgetPin.mutateAsync(undefined) })}>Forget its web certificate…</Menu.Item>}
          {stagedByHand(device) && <ScfMenuItem device={device} />}
          <Menu.Label>Changes the device (approved plan)</Menu.Label>
          {can(device, 'supports_restart') && <Menu.Item leftSection={<IconPower size={14} />} onClick={restart.open}>Restart…</Menu.Item>}
          {can(device, 'supports_license_file') && <Menu.Item leftSection={<IconCertificate size={14} />} onClick={license.open}>Load license…</Menu.Item>}
          {(device.driver_id.includes('aos_switch') || consoleOnly) && <Menu.Item component={Link}
            to={staged ? paths.stage(device.project_id, 2, { console: device.id }) : paths.console(device.id)}
            leftSection={<IconTerminal2 size={14} />}>Console setup</Menu.Item>}
          {/* A team model (D-144): a new unit is staged in Stage a system; a configured one (a live
              site) gets its new configuration the way its model takes it. */}
          {staged && <Menu.Item component={Link} to={paths.stageCard(device.project_id, device.id)} leftSection={<IconRocket size={14} />}>
            Stage it in Stage a system…</Menu.Item>}
          {staged && <Menu.Item component={Link} to={paths.reload(device.id)} leftSection={<IconFileText size={14} />}>
            {can(device, 'supports_guided_staging') ? 'Load a new SCF…' : 'Load a new configuration…'}</Menu.Item>}
          {!staged && <Menu.Item leftSection={<IconRocket size={14} />}
              onClick={() => void navigate(paths.planNew({ system: device.project_id, devices: device.id }))}>Make a plan…</Menu.Item>}
          {(onEdit || onDelete) && <Menu.Divider />}
          {onEdit && <>
            <ReasonMenuItem reason="A plan is changing it now." leftSection={<IconEdit size={14} />} disabled={!!device.locked_by_deployment_id} onClick={onEdit}>Edit device…</ReasonMenuItem></>}
          {onDelete && <>
            <ReasonMenuItem reason="A plan is changing it now." color="red" leftSection={<IconTrash size={14} />} disabled={!!device.locked_by_deployment_id} onClick={onDelete}>Delete…</ReasonMenuItem></>}
        </Menu.Dropdown>
      </Menu>

      {consoleOpen && <ConsoleWindowDialog device={device} opened onClose={consoleWindow.close} />}
      {servicesOpen && <ServicesDialog device={device} opened onClose={servicesWindow.close} />}

      {confirmDialog}
      <Modal opened={!!info} onClose={() => setInfo(null)} title={`Information · ${device.name}`}>
        {info && <DeviceInfo device={info} />}
      </Modal>

      <Modal opened={licenseOpen} onClose={license.close} title={`Load a license on ${device.name}`}>
        <Stack>
          <Text size="sm">Choose the license file the project lead sent. UNDM keeps it for this device (never shown), makes a plan
            that loads it, and opens the plan: check it, approve and run. The unit fetches the file from this PC and restarts with
            it; UNDM waits until it answers again.</Text>
          <FileInput label="License file" placeholder="Choose the .lic file" value={licenseFile} onChange={setLicenseFile} clearable />
          <WhereItRuns devices={[device]} value={licenseVia} onChange={setLicenseVia} need="supports_license_file" />
          {real && <Notice kind="caution" compact>Experimental: this way of loading a license has not been run on a FortiGate yet. Afterwards,
            check the license status on its web page (System → FortiGuard).</Notice>}
          <SafetyHint real={real} />
          <DialogError error={makeLicense.error} />
          <Group align="flex-start" justify="flex-end">
            <Button variant="default" onClick={license.close} data-autofocus>Cancel</Button>
            <ReasonButton reason={!licenseFile ? 'Choose the license file first.' : safetyWhy} disabled={!licenseFile || writesOff} loading={makeLicense.isPending} leftSection={<IconCertificate size={16} />}
              onClick={() => makeLicense.mutate(undefined, { onSuccess: (p) => { license.close(); setLicenseFile(null); void navigate(paths.plan(p.id)); } })}>
              Make the license plan</ReasonButton>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={restartOpen} onClose={restart.close} title={`Restart ${device.name}`}>
        <Stack>
          <Text size="sm">UNDM makes a plan that restarts the device. You see what it will send, approve it, then run it; UNDM waits
            until the device answers again (same serial number) and records it all.</Text>
          <Notice kind="caution" compact>Changes that were not saved on the device are lost: it starts with its saved configuration.
</Notice>
          <SafetyHint real={real} />
          <DialogError error={makeRestart.error} />
          <Group justify="flex-end" align="flex-start">
            <Button variant="default" onClick={restart.close} data-autofocus>Cancel</Button>
            <ReasonButton color="orange" loading={makeRestart.isPending} leftSection={<IconPower size={16} />}
              disabled={writesOff} reason={safetyWhy}
              onClick={() => makeRestart.mutate(undefined, { onSuccess: (p) => { restart.close(); void navigate(paths.plan(p.id)); } })}>
              Make the restart plan</ReasonButton>
          </Group>
        </Stack>
      </Modal>
    </>
  );
}

/** What UNDM last read from the device, in a few rows (Read information). */
export function DeviceInfo({ device }: { device: Device }) {
  const facts = { ...((device.observed_facts ?? {}) as Record<string, unknown>), ...(((device.observed_facts ?? {}) as { extra?: Record<string, unknown> }).extra ?? {}) };
  const rows = MAIN_FACTS.filter((k) => facts[k] !== undefined && facts[k] !== null && facts[k] !== '');
  const text = rows.map((k) => `${factLabel(k)}: ${String(facts[k])}`).join('\n');
  return (
    <Stack gap="xs">
      <Table aria-label="Information read from the device" verticalSpacing={4}>
        <Table.Tbody>
          {rows.map((k) => <Table.Tr key={k}><Table.Td c="dimmed">{factLabel(k)}</Table.Td><Table.Td ff="monospace">{String(facts[k])}</Table.Td></Table.Tr>)}
        </Table.Tbody>
      </Table>
      <Group justify="space-between">
        <Text size="xs" c="dimmed">Read {fmtDate(device.facts_retrieved_at)}</Text>
        <Button size="xs" variant="default" leftSection={<IconClipboard size={14} />}
          onClick={() => void navigator.clipboard?.writeText(text).then(() => showSuccess('Copied'))}>Copy</Button>
      </Group>
    </Stack>
  );
}
