import { Button, Group, Modal, SegmentedControl, Select, SimpleGrid, Stack, Textarea, TextInput } from '@mantine/core';
import { IconFlask } from '@tabler/icons-react';
import { useState } from 'react';

import { DialogError } from '../../components/ConfirmDialog';
import { useAction, useDeviceModels, useDrivers, useLoginDefaults, useProjectDevices } from '../../hooks/queries';
import { api } from '../../services/api';
import type { DeviceInput } from '../../types/api';
import { driverLabel } from '../../services/labels';
import { addressProblem } from '../../services/validation';
import { ROLES, roleDefaults, roleName } from '../stage/roles';
import { placeOf } from '../stage/wizardMemory';
import { Notice } from '../../components/Notice';
import { Hint } from '../../components/Hint';
import { ReasonButton } from '../../components/ReasonButton';
import { LoginSelect } from '../logins/LoginSelect';

const PROTOCOLS = [
  { value: 'ssh', label: 'SSH' }, { value: 'https_api', label: 'HTTPS API' },
  { value: 'netconf', label: 'NETCONF' }, { value: 'serial', label: 'Serial console' },
];

// management_protocol '' follows the driver's own transport until a person chooses one.
const empty = { name: '', role: '', management_address: '', management_protocol: '', site: '', rack_location: '', notes: '' };

export function AddDeviceModal({ projectId, opened, onClose }:
  { projectId: string; opened: boolean; onClose: () => void }) {
  const models = useDeviceModels();
  const drivers = useDrivers();
  const [modelId, setModelId] = useState<string | null>(null);
  // Like Stage a system (D-141): the kind of devices the system already has, else the kind its
  // wizard was last used with, else real devices on the bench.
  const existing = useProjectDevices(projectId);
  const defaultKind: 'simulated' | 'real' = existing.data?.length
    ? (existing.data.some((d) => d.environment !== 'simulated') ? 'real' : 'simulated')
    : placeOf(projectId)?.mode ?? 'real';
  const [chosenKind, setKind] = useState<'simulated' | 'real' | null>(null);
  const kind = chosenKind ?? defaultKind;
  const loginDefaults = useLoginDefaults();
  const [credentialRef, setCredentialRef] = useState<string | null>(null);
  const [form, setForm] = useState(empty);
  const create = useAction((body: Parameters<typeof api.createDevice>[1]) => api.createDevice(projectId, body), 'Device added', { errorInDialog: true });
  const model = models.data?.find((m) => m.model_id === modelId);
  const isSim = (id: string) => drivers.data?.find((d) => d.driver_id === id)?.simulated ?? id.startsWith('mock.');
  const driverId = model?.drivers.find((id) => (kind === 'simulated' ? isSim(id) : !isSim(id)));
  const driver = drivers.data?.find((d) => d.driver_id === driverId);
  // Reached over its console cable only (the modem): no address from the factory; its network
  // address is set after staging on the In the network tab (D-138).
  const consoleOnly = !!driver && driver.capabilities.includes('supports_serial_console')
    && !driver.capabilities.includes('supports_ssh');
  const set = (k: keyof typeof empty) => (e: { currentTarget: { value: string } }) =>
    setForm({ ...form, [k]: e.currentTarget.value });
  // How it connects follows its driver; a person can still change it.
  const protocol = form.management_protocol || protocolOf(driver?.transport);
  const example = ROLES.find((r) => r.model === model?.model)?.address;
  // A model Stage a system stages gets the same roles, address and default login as there (D-141).
  const teamRoles = ROLES.filter((r) => r.model === model?.model);
  const chooseRole = (title: string | null, m = model, k = kind) => {
    const role = ROLES.find((r) => r.title === title && r.model === m?.model);
    setForm((f) => ({ ...f, role: title ?? '',
      management_address: f.management_address || role?.address || '',
      management_protocol: f.management_protocol || (role?.protocol ?? '') }));
    const login = role && k === 'real' ? roleDefaults(role, loginDefaults.data).login : null;
    if (login) setCredentialRef((c) => c ?? login);
  };
  const chooseModel = (id: string | null) => {
    setModelId(id);
    const m = models.data?.find((x) => x.model_id === id);
    const roles = ROLES.filter((r) => r.model === m?.model);
    const taken = new Set((existing.data ?? []).map((d) => d.role));
    const free = roles.find((r) => !taken.has(r.title)) ?? roles[0];
    if (free) chooseRole(free.title, m);
  };
  const addressError = form.management_address.trim() ? addressProblem(form.management_address) : null;
  const reason = !model ? 'Choose the device model.'
    : !driverId ? `UNDM cannot reach a real ${model.model} yet: choose Simulated device.`
    : !form.name.trim() ? 'Type its name.'
    : addressError ? addressError
    : kind === 'real' && !consoleOnly && !form.management_address.trim() ? 'Type its address: UNDM reaches it there.'
    : null;

  const submit = () => {
    if (!model || !driverId) return;
    create.mutate({
      ...form, management_protocol: protocol as DeviceInput['management_protocol'],
      manufacturer: model.manufacturer, product_family: model.product_family, model: model.model,
      category: model.category, os_family: model.os_family, driver_id: driverId,
      environment: kind === 'simulated' ? 'simulated' : 'lab',
      credential_ref_id: kind === 'real' ? credentialRef : null,
    }, { onSuccess: () => { setForm(empty); setModelId(null); setCredentialRef(null); setKind(null); onClose(); } });
  };

  return (
    <Modal opened={opened} onClose={onClose} title="Add device" size="lg">
      <Stack>
        <Select
          label="Device model" required searchable placeholder="Choose the model"
          data={(models.data ?? []).map((m) => ({ value: m.model_id, label: `${m.manufacturer} ${m.model} (${m.category.replaceAll('_', ' ')})` }))}
          value={modelId} onChange={chooseModel}
        />
        <SegmentedControl value={kind} onChange={(v) => {
          setKind(v as 'simulated' | 'real');
          if (v === 'real' && form.role) chooseRole(form.role, model, 'real');
        }} data={[
          { value: 'simulated', label: 'Simulated device' }, { value: 'real', label: 'Real device on the bench' }]}
          aria-label="Simulated or real device" />
        {model && kind === 'simulated' && (
          <Hint icon={<IconFlask size={14} />}>{model.manufacturer} {model.model}: a simulated device that exists only inside UNDM.
            Use it to try plans safely.</Hint>
        )}
        {model && kind === 'real' && (
          driverId ? (
            <Notice kind="caution" compact title="Real device: use isolated test equipment"
              details={driver?.notes.length ? <ul style={{ margin: 0, paddingLeft: 18 }}>{driver.notes.map((n) => <li key={n}>{n}</li>)}</ul> : undefined}>
              UNDM connects {connectsWords(driver?.transport)} ({driverLabel(driverId, drivers.data)}). Reading is always allowed;
              changes need an approved plan and Real-device changes on (Settings → Safety).
            </Notice>
          ) : <Hint>UNDM cannot reach a real {model.model} yet: only a simulated one can be added.</Hint>
        )}
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <TextInput label="Device name" required value={form.name} onChange={set('name')} />
          {teamRoles.length > 0
            ? <Select label="Role" data={teamRoles.map((r) => ({ value: r.title, label: roleName(r) }))}
              value={teamRoles.some((r) => r.title === form.role) ? form.role : null} onChange={(v) => chooseRole(v)}
              description="As in Stage a system: its file, steps and default login follow it." />
            : <TextInput label="Role" placeholder="e.g. LTE switch" value={form.role} onChange={set('role')} />}
          <TextInput label="Address" description={consoleOnly
            ? 'Reached over its console cable: no address needed. After staging, its network address is set on the In the network tab.'
            : 'The address UNDM reaches it at (factory address for a new unit)'}
            placeholder={consoleOnly ? 'None (console cable)' : `e.g. ${example || '192.0.2.1'}`}
            value={form.management_address} onChange={set('management_address')} error={addressError} />
          <Select label="Connects by" data={PROTOCOLS} value={protocol}
            onChange={(v) => setForm({ ...form, management_protocol: v ?? '' })} />
          <TextInput label="Site" value={form.site} onChange={set('site')} />
          <TextInput label="Rack / physical location" value={form.rack_location} onChange={set('rack_location')} />
          {kind === 'real' && (
            <LoginSelect projectId={projectId} label="Login" maw={9999} value={credentialRef} onChange={setCredentialRef} />
          )}
        </SimpleGrid>
        <Textarea label="Notes" autosize minRows={2} value={form.notes} onChange={set('notes')} />
        <DialogError error={create.error} />
        <Group align="flex-start" justify="flex-end">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <ReasonButton onClick={submit} loading={create.isPending} disabled={!!reason} reason={reason}>Add device</ReasonButton>
        </Group>
      </Stack>
    </Modal>
  );
}

/** "Connects by" for a driver's transport (its DriverInfo): console, its portal by hand, or SSH. */
function protocolOf(transport?: string): string {
  if (!transport) return 'ssh';
  if (transport.startsWith('console')) return 'serial';
  if (transport.startsWith('https')) return 'https_api';
  return 'ssh';
}

function connectsWords(transport?: string): string {
  if (transport?.startsWith('console')) return 'over its console cable';
  if (transport?.includes('by hand')) return 'only to check its portal: a person stages it by hand';
  return 'over SSH';
}
