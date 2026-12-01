import { screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { mockApi, renderAt } from './render';

/** Add device (D-138): a console-only model needs no address, and the button says what is missing. */
const models = [
  { model_id: 'nokia-7705-sar-hmc', manufacturer: 'Nokia', product_family: '7705 SAR', model: '7705 SAR-Hmc', category: 'router',
    os_family: 'SR OS', drivers: ['mock.nokia.sar', 'console.nokia.sar'], support: '', notes: '' },
  { model_id: 'aruba-2930f', manufacturer: 'Aruba', product_family: '2930F', model: '2930F', category: 'switch',
    os_family: 'ArubaOS-Switch', drivers: ['mock.aruba.aos_switch', 'ssh.aruba.aos_switch'], support: '', notes: '' },
];
const driver = (driver_id: string, simulated: boolean, transport: string, capabilities: string[]) => ({
  driver_id, platform: '', simulated, vendor: '', os_family: '', description: '', capabilities,
  maturity: simulated ? 'simulation' : 'experimental', transport, notes: [] });
const drivers = [
  driver('mock.nokia.sar', true, 'simulated', ['supports_serial_console']),
  driver('console.nokia.sar', false, 'console', ['supports_serial_console', 'supports_configuration_apply']),
  driver('mock.aruba.aos_switch', true, 'simulated', ['supports_ssh']),
  driver('ssh.aruba.aos_switch', false, 'ssh', ['supports_ssh']),
];

async function open(calls = mockApi({
  '/projects/p1': { id: 'p1', name: 'Practice B007', description: '', site: '', purpose: '', created_at: '', updated_at: '' },
  '/device-models': models, '/drivers': drivers, '/projects/p1/credential-refs': [{ id: 'c1', name: 'modem login' }],
  '/projects/p1/devices': [],
})) {
  const { default: userEvent } = await import('@testing-library/user-event');
  renderAt('/systems/p1');
  await userEvent.click(await screen.findByRole('button', { name: 'Add device' }));
  const dialog = await screen.findByRole('dialog', { name: 'Add device' });
  const add = () => within(dialog).getByRole('button', { name: 'Add device' });
  const choose = async (label: string) => {
    await userEvent.click(within(dialog).getByRole('combobox', { name: /Device model/ }));
    await userEvent.click((await screen.findAllByRole('option', { name: label, hidden: true }))[0]);
  };
  return { userEvent, dialog, add, choose, calls };
}

describe('add device', () => {
  it('a real modem is added without an address: it is reached over its console cable', async () => {
    const { userEvent, dialog, add, choose, calls } = await open();
    expect(add()).toBeDisabled();
    expect(add()).toHaveAccessibleDescription('Choose the device model.');
    await choose('Nokia 7705 SAR-Hmc (router)');
    await userEvent.click(within(dialog).getByText('Real device on the bench'));
    expect(add()).toHaveAccessibleDescription('Type its name.');
    await userEvent.type(within(dialog).getByRole('textbox', { name: /Device name/ }), 'abc-modem');
    expect(within(dialog).getByText(/Reached over its console cable: no address needed/)).toBeInTheDocument();
    expect(within(dialog).getByText(/UNDM connects over its console cable/)).toBeInTheDocument();
    expect(add()).toBeEnabled();
    await userEvent.click(add());
    await vi.waitFor(() => expect(calls.some((c) => c.url === '/api/projects/p1/devices' && c.init?.method === 'POST')).toBe(true));
    const body = JSON.parse(String(calls.find((c) => c.url === '/api/projects/p1/devices' && c.init?.method === 'POST')?.init?.body));
    expect(body).toMatchObject({ name: 'abc-modem', driver_id: 'console.nokia.sar', environment: 'lab',
      management_address: '', management_protocol: 'serial' });
  });

  it('a real switch needs its address, and the button says so', async () => {
    const { userEvent, dialog, add, choose } = await open();
    await choose('Aruba 2930F (switch)');
    await userEvent.click(within(dialog).getByText('Real device on the bench'));
    await userEvent.type(within(dialog).getByRole('textbox', { name: /Device name/ }), 'abc-sw-a');
    await userEvent.clear(within(dialog).getByRole('textbox', { name: /Address/ }));
    expect(add()).toBeDisabled();
    expect(add()).toHaveAccessibleDescription('Type its address: UNDM reaches it there.');
    await userEvent.type(within(dialog).getByRole('textbox', { name: /Address/ }), '192.0.2.10');
    expect(add()).toBeEnabled();
  });

  it('a team model gets the role, address and kind Stage a system would give it (D-141)', async () => {
    const { userEvent, dialog, add, choose, calls } = await open();
    // A new system adds real devices, as Stage a system does, unless told otherwise.
    expect(within(dialog).getByRole('radio', { name: 'Real device on the bench' })).toBeChecked();
    await choose('Aruba 2930F (switch)');
    const role = within(dialog).getByRole('combobox', { name: 'Role' });
    expect(role).toHaveValue('BH-DMZ switch · Aruba 2930F (OOBM port 2)');
    await userEvent.click(role);
    expect(await screen.findByRole('option', { name: 'LTE switch · Aruba 2930F (OOBM port 3)', hidden: true })).toBeInTheDocument();
    await userEvent.keyboard('{Escape}');
    const address = (within(dialog).getByRole('textbox', { name: /Address/ }) as HTMLInputElement).value;
    expect(address).toBe('192.168.1.1');  // the role's bench address
    await userEvent.type(within(dialog).getByRole('textbox', { name: /Device name/ }), 'abc-BhDmz-1');
    await userEvent.click(add());
    await vi.waitFor(() => expect(calls.some((c) => c.url === '/api/projects/p1/devices' && c.init?.method === 'POST')).toBe(true));
    const body = JSON.parse(String(calls.find((c) => c.url === '/api/projects/p1/devices' && c.init?.method === 'POST')?.init?.body));
    expect(body).toMatchObject({ role: 'Aruba 2930F (OOBM port 2)', environment: 'lab', driver_id: 'ssh.aruba.aos_switch',
      management_address: address });
  });
});
