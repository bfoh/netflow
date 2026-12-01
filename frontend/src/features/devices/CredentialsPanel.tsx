import { ActionIcon, Anchor, Button, Card, Checkbox, Group, Modal, PasswordInput, Stack, Table, Text, TextInput, Tooltip } from '@mantine/core';
import { Tag } from '../../components/Badges';
import { useDisclosure } from '@mantine/hooks';
import { IconKey, IconPlus, IconShieldLock, IconTrash } from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router';

import { DialogError } from '../../components/ConfirmDialog';
import { useConfirm } from '../../hooks/useConfirm';
import { useAction, useCredentialRefs, useSharedLogins } from '../../hooks/queries';
import { api } from '../../services/api';
import type { CredentialRef } from '../../types/api';
import { Hint } from '../../components/Hint';
import { paths } from '../../paths';
import { ReasonButton } from '../../components/ReasonButton';

/** Username/password entry. The password goes straight to the backend, which writes it to
 *  the system's password store (Windows Credential Manager); it is never shown again or stored in the UNDM database. */
function SecretForm({ onSubmit, busy, submitLabel }:
  { onSubmit: (u: string, p: string) => void; busy: boolean; submitLabel: string }) {
  const [u, setU] = useState('');
  const [p, setP] = useState('');
  const [none, setNone] = useState(false);
  return (
    <Stack>
      <TextInput label="Device username" value={u} onChange={(e) => setU(e.currentTarget.value)} autoComplete="off" />
      <PasswordInput label="Device password" value={none ? '' : p} disabled={none} onChange={(e) => setP(e.currentTarget.value)} autoComplete="new-password" />
      <Checkbox label="No password (factory-default device)" checked={none} onChange={(e) => setNone(e.currentTarget.checked)} />
      <ReasonButton reason={!u ? 'Give the username first.' : 'Give the password, or tick “No password”.'} onClick={() => onSubmit(u, none ? '' : p)} loading={busy} disabled={!u || (!p && !none)}>{submitLabel}</ReasonButton>
    </Stack>
  );
}

/** Logins of one system (with the logins for all systems listed read-only), or, without a
 *  system, the logins for all systems (Settings → Logins, D-105). */
export function CredentialsPanel({ projectId }: { projectId?: string }) {
  const own = useCredentialRefs(projectId ?? '');
  const all = useSharedLogins();
  const refs = projectId ? own : all;
  const [opened, { open, close }] = useDisclosure();
  const [name, setName] = useState('');
  const [editing, setEditing] = useState<CredentialRef | null>(null);
  const create = useAction(async ({ u, p }: { u: string; p: string }) => {
    const ref = projectId ? await api.createCredentialRef(projectId, { name, provider: 'keyring' })
      : await api.createSharedLogin({ name, provider: 'keyring' });
    try {
      return await api.setCredentialSecret(ref.id, u, p);
    } catch (e) {
      await api.deleteCredentialRef(ref.id); // do not leave an empty reference behind
      throw e;
    }
  }, 'Login stored in Windows Credential Manager', { errorInDialog: true });
  const update = useAction(({ id, u, p }: { id: string; u: string; p: string }) => api.setCredentialSecret(id, u, p), 'Password updated', { errorInDialog: true });
  const del = useAction((id: string) => api.deleteCredentialRef(id), 'Login deleted', { errorInDialog: true });
  const [ask, confirmDialog] = useConfirm();

  return (
    <Stack>
      {confirmDialog}
      <Hint icon={<IconShieldLock size={14} />}>
        A login is a user name and password for a device. Passwords are kept in your Windows Credential Manager, not in UNDM,
        and cannot be viewed again here.{' '}
        {projectId
          ? <>Logins used by every system belong in <Anchor component={Link} to={paths.settings('logins')} size="xs">Settings → Logins</Anchor>; add one here only for a device of this system that differs.</>
          : <>Every system can use these logins, the tunnel key included: store them once here.</>}
      </Hint>
      <Group><Button leftSection={<IconPlus size={16} />} onClick={() => { setName(''); open(); }}>Add login</Button></Group>
      <Card withBorder padding={0}>
        <Table.ScrollContainer minWidth={480}>
          <Table aria-label="Logins" verticalSpacing="xs" horizontalSpacing="md">
            <Table.Thead><Table.Tr><Table.Th>Name</Table.Th><Table.Th>Stored in</Table.Th><Table.Th>Password set</Table.Th><Table.Th w={110} /></Table.Tr></Table.Thead>
            <Table.Tbody>
              {(refs.data ?? []).map((r) => (
                <Table.Tr key={r.id}>
                  <Table.Td>{r.name}{projectId && r.shared && <Tag ml="xs" size="xs" tone="neutral">all systems</Tag>}</Table.Td>
                  <Table.Td>{r.provider === 'keyring' ? 'Windows Credential Manager' : 'Set when UNDM starts (not changeable here)'}</Table.Td>
                  <Table.Td>{r.has_secret === null ? <Tag tone="warning">cannot be read now</Tag>
                    : r.has_secret ? <Tag tone="success">yes</Tag> : <Tag tone="neutral">no</Tag>}</Table.Td>
                  <Table.Td>
                    {projectId && r.shared ? <Anchor component={Link} to={paths.settings('logins')} size="xs">In Settings</Anchor> : <Group gap={4}>
                      {r.provider === 'keyring' && <Tooltip label="Set username/password"><ActionIcon variant="subtle" aria-label={`Set password for ${r.name}`} onClick={() => setEditing(r)}><IconKey size={16} /></ActionIcon></Tooltip>}
                      <Tooltip label="Delete"><ActionIcon variant="subtle" color="red" aria-label={`Delete ${r.name}`}
                        onClick={() => ask({ title: `Delete login "${r.name}"?`, confirmLabel: 'Delete login',
                          message: `${r.shared ? 'Devices of every system' : 'Devices'} using it lose their login until you choose another one. The password is removed from Credential Manager.`,
                          onConfirm: () => del.mutateAsync(r.id) })}><IconTrash size={16} /></ActionIcon></Tooltip>
                    </Group>}
                  </Table.Td>
                </Table.Tr>
              ))}
              {refs.data?.length === 0 && <Table.Tr><Table.Td colSpan={4}><Text c="dimmed" ta="center" p="md">{projectId ? <>No logins of this system only. Most logins are shared by every system: <Anchor component={Link} to={paths.settings('logins')} size="sm">Settings → Logins</Anchor>.</> : 'No logins for all systems yet. Add the approved, factory and FortiGate base logins and the tunnel key.'}</Text></Table.Td></Table.Tr>}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </Card>
      <Modal opened={opened} onClose={close} title="Add login">
        <Stack>
          <TextInput label="Name" placeholder="e.g. switch approved login" value={name} onChange={(e) => setName(e.currentTarget.value)} />
          {name.trim() && <SecretForm busy={create.isPending} submitLabel="Store login"
            onSubmit={(u, p) => create.mutate({ u, p }, { onSuccess: close })} />}
          <DialogError error={create.error} />
        </Stack>
      </Modal>
      <Modal opened={!!editing} onClose={() => setEditing(null)} title={`Set password: ${editing?.name ?? ''}`}>
        {editing && <SecretForm busy={update.isPending} submitLabel="Update"
          onSubmit={(u, p) => update.mutate({ id: editing.id, u, p }, { onSuccess: () => setEditing(null) })} />}
        <DialogError error={update.error} />
      </Modal>
    </Stack>
  );
}
