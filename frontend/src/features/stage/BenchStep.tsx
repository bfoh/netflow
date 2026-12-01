import { Box, Anchor, Button, Card, Code, Group, List, Stack, Table, Text, Title } from '@mantine/core';
import { InlineStatus } from '../../components/InlineStatus';
import { IconCheck, IconPlugConnected, IconTerminal2 } from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router';

import { EnvironmentBadge, Tag } from '../../components/Badges';
import { Hint } from '../../components/Hint';
import { SafetyHints } from '../../components/SafetyHint';
import { useAction, usePolicy } from '../../hooks/queries';
import { api } from '../../services/api';
import type { Device, OperationResult } from '../../types/api';
import { addressTakenBy, canMoveAside, CONSOLE_DONE, type Role } from './roles';
import { Notice } from '../../components/Notice';
import { paths } from '../../paths';
import { ReasonButton } from '../../components/ReasonButton';


/** Why a device cannot be tested yet: its console work comes first (a real device only: it
 *  does not answer before), or it has no login. */
function waitsFor(role: Role, device: Device): 'console' | 'login' | null {
  const real = device.environment !== 'simulated';
  if (real && role.steps.includes('console') && !CONSOLE_DONE.has(device.provisioning_status)) return 'console';
  if (real && !device.credential_ref_id && !role.guided) return 'login';
  return null;
}

/** Step 3: cabling, safety switches, and whether each device answers. */
export function BenchStep({ roles }: { roles: { role: Role; device: Device }[] }) {
  const policy = usePolicy();
  // Each answer stays in the device's row; a refused test (e.g. no login chosen) too, so no
  // pop-up covers the table being checked.
  const [results, setResults] = useState<Record<string, { ok: boolean; message: string; loginRefused?: boolean }>>({});
  const check = async (d: Device) => {
    try {
      const r: OperationResult = await api.runOperation(d.id, 'check_reachability');
      setResults((prev) => ({ ...prev, [d.id]: { ok: r.status === 'success', message: r.message, loginRefused: !!r.login_refused } }));
    } catch (e) {
      setResults((prev) => ({ ...prev, [d.id]: { ok: false, message: e instanceof Error ? e.message : String(e) } }));
    }
  };
  const test = useAction(check, undefined, { errorInDialog: true });
  // Test all (D-121): every device that can be tested now, one after the other.
  const ready = roles.filter(({ role, device }) => !waitsFor(role, device));
  const testAll = useAction(async () => { for (const { device } of ready) await check(device); }, undefined, { errorInDialog: true });
  const real = roles.some(({ device }) => device.environment !== 'simulated');
  return (
    <Stack>
      <Card withBorder>
        <Title order={2} mb="xs">Cabling</Title>
        <List size="sm" spacing={4} mb="sm">
          <List.Item>Connect the PC and every device to one small switch that is connected to nothing else, with one cable per device (two would make a loop).</List.Item>
          <List.Item>Give the PC's wired adapter two addresses, one per factory network, for example <Code>192.168.1.50/24</Code> and <Code>192.0.2.50/24</Code> (Windows: adapter settings → IPv4 → Advanced). UNDM does not change your PC's network settings.</List.Item>
          <List.Item>Aruba switches: the USB console cable goes to the PC first, for the console setup. One cable is enough: move it from one switch to the other.</List.Item>
          {roles.some(({ role }) => role.guided) && (
            <List.Item>Nokia Flexi BBU: its LMP port to this PC (or to the small switch). Add <Code>192.168.255.126/24</Code> to the PC&apos;s adapter on that cable; its portal answers at 192.168.255.129 in the browser.</List.Item>
          )}
          {roles.some(({ role }) => role.consoleCable) && (
            <List.Item>Nokia modem: its console cable only, at speed 115200. It is not plugged into the small switch.</List.Item>
          )}
          <List.Item>Allow incoming TFTP on this PC (UDP port 69): devices fetch firmware and files from UNDM. A blocked transfer is reported as such.</List.Item>
        </List>
        <Table.ScrollContainer minWidth={560}>
          <Table verticalSpacing={4} aria-label="Cabling per device">
            <Table.Thead><Table.Tr><Table.Th>Device</Table.Th><Table.Th>Cable</Table.Th><Table.Th>Address now</Table.Th><Table.Th>After its file</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {roles.map(({ role, device }) => (
                <Table.Tr key={role.key}>
                  <Table.Td><Text size="sm" fw={600}>{role.title}</Text></Table.Td>
                  <Table.Td><Text size="sm">{role.cable}</Text></Table.Td>
                  <Table.Td><Text size="sm" ff="monospace">{device.management_address || '—'}</Text></Table.Td>
                  <Table.Td><Text size="sm" ff="monospace">{!role.addressAfter ? '—' : device.management_address === role.addressAfter ? 'same' : role.addressAfter}</Text></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
        {roles.map(({ role, device }) => {
          const other = addressTakenBy(role, device, roles);
          return other ? (
            <Notice key={role.key} kind="caution" compact mt="sm">
              {device.name} and {other.name} both end at {role.addressAfter}. Run {other.name} first. {canMoveAside(other)
                ? `The plan of ${device.name} then switches off ${other.name}’s management port until its next power-on: no cable to unplug.`
                : `When it shows Staged, unplug it from the small switch, then run ${device.name}.`}
            </Notice>
          ) : null;
        })}
      </Card>
      {real && <SafetyHints firmware />}
      {real && policy.data?.firmware_require_separate_approver !== false && (
        <Hint>Staging alone? Firmware plans need a second person to approve them: when you approve one you made,
          tick “I am staging alone”. The rule is off for that approval only.</Hint>
      )}
      <Card padding={0}>
        <Group align="flex-start" justify="space-between" p="md" pb="xs" wrap="wrap">
          <Title order={2}>Does each device answer?</Title>
          <ReasonButton reason={ready.length === 0 ? 'No device can be tested yet: each waits for its console setup or its login (below).' : null} size="sm" leftSection={<IconPlugConnected size={16} />} disabled={ready.length === 0 || test.isPending}
            loading={testAll.isPending} onClick={() => testAll.mutate(undefined)}>Test all ({ready.length})</ReasonButton>
        </Group>
        <Table.ScrollContainer minWidth={640}>
          <Table verticalSpacing="sm" horizontalSpacing="md" aria-label="Test connection per device">
            <Table.Thead><Table.Tr><Table.Th>Device</Table.Th><Table.Th w={180}>Address</Table.Th><Table.Th w={190}>Console setup</Table.Th>
              <Table.Th w={300}>Connection</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {roles.map(({ role, device }) => {
                const r = results[device.id];
                const needsConsole = role.steps.includes('console');
                // A factory unit whose plan starts with its first login refuses the approved
                // login until that step sets it: expected, not a problem (never connected yet).
                const expected = !!r && !r.ok && !!r.loginRefused && role.steps[0] === 'first_login'
                  && !device.last_connection_at;
                return (
                  <Table.Tr key={role.key}>
                    <Table.Td>
                      <Anchor component={Link} to={paths.device(device.id)} fw={600} size="sm">{device.name}</Anchor>
                      <Group gap={6} mt={2}><Text size="xs" c="dimmed">{role.title}</Text><EnvironmentBadge env={device.environment} /></Group>
                    </Table.Td>
                    <Table.Td>{device.management_address
                      ? <Text size="sm" ff="monospace">{device.management_address}</Text>
                      : role.consoleCable
                        ? <Text size="sm">Console <Text span size="sm" ff="monospace">{device.console_port || '—'}</Text></Text>
                        : <Text size="sm" c="dimmed">—</Text>}</Table.Td>
                    <Table.Td>
                      {needsConsole ? (
                        CONSOLE_DONE.has(device.provisioning_status)
                          ? <Tag tone="success" icon={<IconCheck size={12} />}>Done</Tag>
                          : <Button size="xs" variant="light" component={Link} to={paths.stage(device.project_id, 2, { console: device.id })}
                            leftSection={<IconTerminal2 size={14} />}>Open console setup</Button>
                      ) : <Text size="sm" c="dimmed">—</Text>}
                    </Table.Td>
                    <Table.Td>
                      {waitsFor(role, device) === 'console' ? (
                        <Text size="sm" c="dimmed">{role.consoleCable
                          ? 'After its first access (it saves the console port)'
                          : 'After its console setup (it then answers at its address)'}</Text>
                      ) : waitsFor(role, device) === 'login' ? (
                        <Text size="sm">Choose its login first:{' '}
                          <Anchor component={Link} to={paths.stage(device.project_id, 0)} size="sm">step 1, “Its login”</Anchor></Text>
                      ) : (
                        <>
                          <Group gap="xs" wrap="nowrap">
                            <Button size="xs" variant="light" leftSection={<IconPlugConnected size={14} />}
                              loading={test.isPending && test.variables?.id === device.id} disabled={testAll.isPending}
                              onClick={() => test.mutate(device)}>Test</Button>
                            {r && <Tag tone={r.ok ? 'success' : expected ? 'neutral' : 'danger'}>
                              {r.ok ? 'Connected' : expected ? 'Expected now' : 'Did not connect'}</Tag>}
                          </Group>
                          {expected
                            ? <Text size="xs" c="dimmed" mt={2}>A factory FortiGate has no password yet: the first step of its plan logs in as admin with no password and sets this login&apos;s password. <Anchor component={Link} to={paths.stage(device.project_id, 3)} size="xs">Go on to step 4 (Run)</Anchor>.</Text>
                            : r && !r.ok && <Box mt={2}><InlineStatus tone="danger" size="xs">{r.message}</InlineStatus></Box>}
                        </>
                      )}
                    </Table.Td>
                  </Table.Tr>
                );
              })}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </Card>
      <Text size="xs" c="dimmed">Test connection logs in with the device's login.</Text>
    </Stack>
  );
}
