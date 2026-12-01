import { Anchor, Button, Card, Group, Select, Stack, Table, Text, Title } from '@mantine/core';
import { IconTerminal, IconTerminal2, IconWaveSine } from '@tabler/icons-react';
import { useQueries, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router';

import { EnvironmentBadge, Tag } from '../../components/Badges';
import { ActionsHeader, DataTable } from '../../components/DataTable';
import { Hint } from '../../components/Hint';
import { Notice } from '../../components/Notice';
import { useAction, usePolicy } from '../../hooks/queries';
import { paths } from '../../paths';
import { api, sshOpened } from '../../services/api';
import type { CheckAllRow, Device, FileAddresses, FilledAddress, Project } from '../../types/api';
import { connectionOf, waysOf } from '../devices/connection';
import { ConsoleWindowDialog } from '../devices/ConsoleWindowDialog';
import { DeviceMenu } from '../devices/DeviceMenu';
import { ChooseNetworkAddress } from './ChooseNetworkAddress';
import { CopyCommand } from './CopyCommand';
import { DEPLOY_SWITCH_LINE, gatewayOf, READ_SWITCH_LINE } from './network';
import { ReasonButton } from '../../components/ReasonButton';

/**
 * After staging (D-125, D-135): UNDM reaches each device at its network address, through the BFW, and at
 * its bench address: not one or the other. It tries the network address first and uses the first that
 * answers. Each network address comes from the device's file: UNDM fills in the ones its file leaves no
 * doubt about (D-134), a person chooses the others and can change any. Nothing here changes a device or
 * this PC's network settings.
 */
export function NetworkTab({ project, devices }: { project: Project; devices: Device[] }) {
  const policy = usePolicy();
  const [choosing, setChoosing] = useState<Device | null>(null);
  const [consoleFor, setConsoleFor] = useState<Device | null>(null);
  const gateway = gatewayOf(project, devices);
  const real = devices.filter((d) => d.environment !== 'simulated');
  const files = useQueries({ queries: devices.map((d) => ({
    queryKey: ['file-addresses', d.id], queryFn: () => api.fileAddresses(d.id) })) });
  const fileOf = new Map<string, FileAddresses | undefined>(devices.map((d, i) => [d.id, files[i]?.data]));
  const [checkedFrom, setCheckedFrom] = useState('pc');
  const check = useAction((source: string) => api.checkAll(project.id, source),
    (rows) => `Checked ${new Set(rows.map((r) => r.device_id)).size} devices at ${rows.length} addresses`);
  const bfwPings = !!gateway && waysOf(gateway).some((w) => w.capabilities.includes('supports_ping'));
  const checked = new Map<string, CheckAllRow[]>();
  for (const r of check.data ?? []) checked.set(r.device_id, [...(checked.get(r.device_id) ?? []), r]);
  const setGateway = useAction((id: string) => api.setNetworkGateway(project.id, id), 'BFW chosen');
  const missing = devices.filter((d) => !d.network_address);
  // The addresses its files leave no doubt about are filled in by themselves (D-134), once.
  const qc = useQueryClient();
  const [filled, setFilled] = useState<FilledAddress[]>([]);
  const asked = useRef(false);
  useEffect(() => {
    if (asked.current || missing.length === 0) return;
    asked.current = true;
    void api.fillNetworkAddresses(project.id).then((got) => {
      if (got.length === 0) return;
      setFilled(got);
      void qc.invalidateQueries();
    }).catch(() => undefined);
  }, [missing.length, project.id, qc]);
  const withNetwork = real.filter((d) => d.network_address);
  const readOff = withNetwork.length > 0 && policy.data && !policy.data.allow_production_read_only;
  const changesOff = withNetwork.length > 0 && policy.data && !policy.data.allow_production_deployments;
  const hints = devices.flatMap((d) => (fileOf.get(d.id)?.route_hint ? [{ device: d, hint: fileOf.get(d.id)!.route_hint! }] : []));

  return (
    <Stack>
      <Card withBorder>
        <Stack gap={4} maw={760}>
          <Title order={2}>How UNDM reaches this system</Title>
          <Text size="sm">Each device at its network address, through its BFW, and at its bench address. UNDM tries the network
            address first and uses the first that answers, so the same pages work on the bench and with this PC on a port of the
            BFW. It tries a network address only when this PC is in a network of the BFW (read from the BFW’s file): elsewhere the
            same address could be someone else’s device, which must not get the login.</Text>
        </Stack>
        <Select mt="md" maw={420} label="Its BFW" description="The FortiGate this PC is connected to in the network; it routes to every other device."
          placeholder="Choose the BFW" data={devices.map((d) => ({ value: d.id, label: d.name }))} value={gateway?.id ?? null}
          onChange={(v) => { if (v) setGateway.mutate(v); }} allowDeselect={false} />
      </Card>

      {filled.length > 0 && (
        <Notice kind="success" title={`UNDM filled in ${filled.length} network ${filled.length === 1 ? 'address' : 'addresses'} from the devices' files`}>
          Only where a file leaves no doubt: {filled.map((f) => `${f.name} ${f.address} (${f.file}, line ${f.line})`).join('; ')}.
          Check them below; Change… sets another. Devices still showing Choose… have more than one address that fits.
        </Notice>
      )}

      {(readOff || changesOff) && (
        <Notice kind="settled" live={false} title="At their network addresses, the rules for production devices apply"
          details={readOff ? <Stack gap={6}>
            <Text size="sm">To let UNDM log in at the network addresses, add this line to backend\.env on this PC, then restart the backend:</Text>
            <CopyCommand value={READ_SWITCH_LINE} label="the setting" />
          </Stack> : undefined}>
          The site may be live, so a real device reached at its network address counts as a production device there.
          {readOff ? ' UNDM’s own logins there (Test connection, Read information, Back up now) need the start-up setting below; without it UNDM uses the bench address.' : ''}
          {changesOff ? ` Plans there also need ${DEPLOY_SWITCH_LINE} and Real-device changes; without them a plan runs at the bench address.` : ''}
          {' '}Ping and traceroute from this PC, and the SSH and console windows, always work.
        </Notice>
      )}

      <Group justify="space-between" wrap="wrap">
        <Text size="sm" c="dimmed" maw={640}>Check all pings each device twice at each of its addresses, network then bench (from this PC it
          also tries its management port). From the BFW, at the network addresses only. Only this system's addresses.</Text>
        <Group gap="xs">
          {bfwPings && <Button variant="default" leftSection={<IconWaveSine size={16} />} loading={check.isPending && checkedFrom !== 'pc'}
            onClick={() => { setCheckedFrom(gateway!.id); check.mutate(gateway!.id); }}>Check all from the BFW</Button>}
          <Button variant="default" leftSection={<IconWaveSine size={16} />} loading={check.isPending && checkedFrom === 'pc'}
            onClick={() => { setCheckedFrom('pc'); check.mutate('pc'); }}>Check all from this PC</Button>
        </Group>
      </Group>
      <Card withBorder padding={0}>
        <DataTable label="Devices of this system in the network" rowCount={devices.length} minWidth={960}
          empty="No devices yet: add them in Stage a system.">
          <Table.Thead><Table.Tr>
            <Table.Th>Device</Table.Th><Table.Th>Network address</Table.Th><Table.Th>Bench address</Table.Th>
            <Table.Th>UNDM uses</Table.Th><Table.Th style={{ whiteSpace: 'nowrap' }}>Limits in its file</Table.Th>
            {check.data && <Table.Th>{checkedFrom === 'pc' ? 'Check from this PC' : 'Check from the BFW'}</Table.Th>}<ActionsHeader />
          </Table.Tr></Table.Thead>
          <Table.Tbody>
            {devices.map((d) => {
              const found = fileOf.get(d.id);
              const ssh = d.environment !== 'simulated' && waysOf(d).some((w) => w.address && !w.problem && w.capabilities.includes('supports_ssh'));
              return (
                <Table.Tr key={d.id}>
                  <Table.Td><Group gap="xs" wrap="nowrap">
                    <Anchor component={Link} to={paths.device(d.id)} fw={600} size="sm" style={{ whiteSpace: 'nowrap' }}>{d.name}</Anchor>
                    <EnvironmentBadge env={d.environment} />{d.id === gateway?.id && <Tag tone="info" size="sm">BFW</Tag>}
                  </Group></Table.Td>
                  <Table.Td><Group align="flex-start" gap="xs" wrap="nowrap">
                    {d.network_address && <Text size="sm" ff="monospace">{d.network_address}</Text>}
                    <ReasonButton reason="A plan is changing it now." size="compact-xs" variant={d.network_address ? 'subtle' : 'light'} disabled={!!d.locked_by_deployment_id}
                      onClick={() => setChoosing(d)} aria-label={`Choose the network address of ${d.name} from its file`}>
                      {d.network_address ? 'Change…' : 'Choose…'}</ReasonButton>
                  </Group></Table.Td>
                  <Table.Td><Text size="sm" ff="monospace">{d.management_address || (consoleCable(d) ? 'console cable' : '—')}</Text></Table.Td>
                  <Table.Td><Uses device={d} /></Table.Td>
                  <Table.Td><Limits found={found} /></Table.Td>
                  {check.data && <Table.Td><Checked rows={checked.get(d.id)} /></Table.Td>}
                  <Table.Td><Group gap={4} wrap="nowrap" justify="flex-end">
                    {d.environment !== 'simulated' && <Button size="compact-xs" variant="default" leftSection={<IconTerminal2 size={12} />}
                      onClick={() => setConsoleFor(d)} aria-label={`Console window for ${d.name}`}>Console…</Button>}
                    {ssh && <SshButton device={d} />}
                    <DeviceMenu device={d} />
                  </Group></Table.Td>
                </Table.Tr>
              );
            })}
          </Table.Tbody>
        </DataTable>
      </Card>

      {hints.length > 0 && (
        <Card withBorder>
          <Title order={3} mb={4}>If this PC cannot reach a device</Title>
          <Hint mb="sm">A suggestion only: UNDM never changes this PC's network settings. If the BFW is not this PC's default way to
            that network, an administrator can add the route in a Windows command prompt (it lasts until the PC restarts).</Hint>
          <Stack gap="xs">
            {hints.map(({ device, hint }) => (
              <div key={device.id}><Text size="sm" mb={2}>{device.name}</Text><CopyCommand value={hint} label={`the route to ${device.name}`} /></div>
            ))}
          </Stack>
        </Card>
      )}

      {choosing && <ChooseNetworkAddress device={choosing} opened onClose={() => setChoosing(null)} />}
      {consoleFor && <ConsoleWindowDialog device={consoleFor} opened onClose={() => setConsoleFor(null)} />}
    </Stack>
  );
}

const consoleCable = (d: Device) => waysOf(d).some((w) => w.via === 'bench' && w.console);

/** The way UNDM used last (else the first it tries), and why it does not try the network address if so. */
function Uses({ device }: { device: Device }) {
  const conn = connectionOf(device);
  const network = waysOf(device).find((w) => w.via === 'network');
  const where = conn.via === 'network' ? 'network' : consoleCable(device) && !conn.address ? 'console cable' : 'bench';
  return (
    <Stack gap={2}>
      <Group gap={6} wrap="nowrap">
        <Text size="sm" ff="monospace">{conn.address || '—'}</Text>
        <Tag tone={conn.via === 'network' ? 'info' : 'neutral'} size="sm">{where}</Tag>
      </Group>
      <Text size="xs" c="dimmed">{conn.answered ? 'Answered last' : device.network_address ? 'Tried first, else the bench' : 'Its only address'}</Text>
      {network?.problem && <Text size="xs" c="dimmed" title={network.problem}>Network address not tried: {network.problem}</Text>}
    </Stack>
  );
}

const VIA_WORD: Record<string, string> = { network: 'Network', bench: 'Bench' };

function Checked({ rows }: { rows?: CheckAllRow[] }) {
  if (!rows || rows.length === 0) return <Text size="sm" c="dimmed">—</Text>;
  return (
    <Stack gap={4}>
      {rows.map((row) => <Group key={`${row.via}-${row.address}`} gap={6} wrap="nowrap">
        <Text size="xs" c="dimmed" w={52}>{VIA_WORD[row.via] ?? row.via}</Text>
        <CheckedTag row={row} />
      </Group>)}
    </Stack>
  );
}

function CheckedTag({ row }: { row: CheckAllRow }) {
  if (row.state === 'no_address') return <Text size="sm" c="dimmed" title={row.note}>No address</Text>;
  if (row.state === 'not_tried') return <Tag tone="neutral" title={row.note}>Not tried</Tag>;
  const replies = row.received === null || row.received === undefined ? null : `${row.received}/${row.sent ?? 2} replies`;
  const port = row.port_open === undefined ? '' : row.port_open ? ' · port open' : ' · port closed';
  const tone = row.state === 'simulated' ? 'simulated' : row.state === 'answers' ? 'success' : 'danger';
  return <Tag tone={tone} title={row.note}>{row.state === 'simulated' ? 'Simulated' : (replies ?? 'ping: Windows only') + port}</Tag>;
}

function SshButton({ device }: { device: Device }) {
  const ssh = useAction(() => api.openSsh(device.id), (r) => sshOpened(device.name, r.address));
  return <Button size="compact-xs" variant="default" leftSection={<IconTerminal size={12} />} loading={ssh.isPending}
    onClick={() => ssh.mutate(undefined)} aria-label={`SSH window for ${device.name}`}>SSH</Button>;
}

function Limits({ found }: { found?: FileAddresses }) {
  if (!found) return <Text size="sm" c="dimmed">—</Text>;
  if (!found.reader) return <Text size="sm" c="dimmed" title="UNDM reads no management limits from this model's file">Not read</Text>;
  if (found.managers.length === 0) return <Text size="sm" c="dimmed">None in its file</Text>;
  if (found.pc_allowed === false) return <Tag tone="warning" title={found.managers.map((m) => m.text).join('; ')}>This PC is outside them</Tag>;
  if (found.pc_allowed) return <Tag tone="success" title={found.managers.map((m) => m.text).join('; ')}>This PC is allowed</Tag>;
  return <Text size="sm">{found.managers.length} in its file</Text>;
}
