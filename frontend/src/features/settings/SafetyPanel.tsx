import { Card, Group, Stack, Switch, Text, Title } from '@mantine/core';
import { InlineStatus } from '../../components/InlineStatus';
import { Tag } from '../../components/Badges';
import { IconLock, IconShieldCheck } from '@tabler/icons-react';

import { usePolicy } from '../../hooks/queries';
import { SWITCHES, useSafetySwitch } from './useSafetySwitch';
import type { Policy } from '../../types/api';
import { Hint } from '../../components/Hint';
import { DEPLOY_SWITCH_LINE, READ_SWITCH_LINE } from '../network/network';
import { StartupSetting } from './StartupSetting';

/** The production rules (D-125, D-135): read at start-up only, shown here with how to change them. */
const PRODUCTION = [
  { key: 'allow_production_read_only', label: 'Log in to production devices', line: READ_SWITCH_LINE,
    about: 'A real device reached at its network address counts as a production device. On: UNDM may log in there to read (Test connection, Read information, Back up now). Off: UNDM uses its bench address.' },
  { key: 'allow_production_deployments', label: 'Plans on production devices', line: DEPLOY_SWITCH_LINE,
    about: 'On (with Real-device changes): approved plans may change a device at its network address. Off: a plan runs at its bench address.' },
] as const;

/** Settings → Safety: the switches that let UNDM change real devices (D-082). */
export function SafetyPanel() {
  const policy = usePolicy();
  const { flip, dialog, pending } = useSafetySwitch();
  const p = policy.data;
  if (!p) return null;

  return (
    <Stack maw={720}>
      <Hint icon={<IconShieldCheck size={14} />}>
        These switches decide whether UNDM may change <b>real</b> devices; they start off. Simulated devices can always be
        changed. Every change is recorded in the audit log and applies to this copy of UNDM only.
      </Hint>
      {SWITCHES.map((info) => {
        const on = Boolean(p[info.key as keyof Policy]);
        const locked = p.locked.includes(info.key);
        const blockedBy = info.needs && !p[info.needs] && on;
        return (
          <Card key={info.key} withBorder>
            <Group justify="space-between" wrap="nowrap" align="flex-start">
              <Stack gap={4}>
                <Group gap="xs">
                  <Title order={2}>{info.label}</Title>
                  <Tag variant={on === info.riskyValue ? 'filled' : 'light'} tone={on === info.riskyValue ? 'danger' : 'neutral'}>
                    {on ? 'ON' : 'off'}
                  </Tag>
                </Group>
                <Text size="sm" c="dimmed">{info.about ?? info.risky}</Text>
                {info.needs && <Text size="xs" c="dimmed">Works only together with Real-device changes.</Text>}
                {blockedBy && <InlineStatus tone="warning" size="xs">Real-device changes are off, so this has no effect yet.</InlineStatus>}
                {locked && (
                  <Group gap={4} align="flex-start" wrap="nowrap"><IconLock size={14} />
                    <StartupSetting line={`UNDM_${info.key.toUpperCase()}=${on ? 'true' : 'false'}`} on={on} fixed /></Group>
                )}
              </Stack>
              <Switch size="lg" checked={on} disabled={locked || pending} aria-label={info.label}
                onChange={(e) => flip(info.key, e.currentTarget.checked)} />
            </Group>
          </Card>
        );
      })}
      <Title order={2} mt="md" id="production">Production devices</Title>
      {PRODUCTION.map((info) => {
        const on = Boolean(p[info.key]);
        return (
          <Card key={info.key} withBorder>
            <Stack gap={4}>
              <Group gap="xs">
                <Title order={3}>{info.label}</Title>
                <Tag variant={on ? 'filled' : 'light'} tone={on ? 'danger' : 'neutral'}>{on ? 'ON' : 'off'}</Tag>
              </Group>
              <Text size="sm" c="dimmed">{info.about}</Text>
              <StartupSetting line={info.line} on={on} />
            </Stack>
          </Card>
        );
      })}
      {dialog}
    </Stack>
  );
}
