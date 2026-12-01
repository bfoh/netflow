import { screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import type { Device, FileAddresses, Project } from '../src/types/api';
import { mockApi, renderAt } from './render';

const device = (over: Partial<Device>): Device => ({
  id: 'd1', project_id: 'p1', name: 'sw1', manufacturer: 'Aruba', product_family: '', model: '2930F',
  hardware_revision: '', category: 'switch', role: '', os_family: 'ArubaOS-Switch', firmware_version: '',
  management_address: '192.168.1.1', management_protocol: 'ssh', management_port: null, management_vrf: '',
  site: '', rack_location: '', driver_id: 'ssh.aruba.aos_switch', credential_ref_id: 'c1', environment: 'lab',
  provisioning_status: 'planned', deployment_status: 'never_deployed', notes: '', tags: [], intent: null,
  observed_facts: null, facts_retrieved_at: null, last_connection_at: null, last_backup_at: null,
  last_deployment_at: null, locked_by_deployment_id: null, bootstrap_profile: null,
  capabilities: ['supports_restart', 'supports_ssh'], created_at: '', updated_at: '',
  ...over,
});
const project = (over: Partial<Project> = {}): Project => ({
  id: 'p1', name: 'Practice B007', description: '', site: '', purpose: '', created_at: '', updated_at: '',
  network_gateway_id: null, ...over,
});
const fw = device({ id: 'fw', name: 'abc-fw', category: 'firewall', model: 'FortiGate-101F', driver_id: 'ssh.fortinet.fortios',
  management_address: '192.168.1.99', network_address: '198.51.100.1', capabilities: ['supports_ssh'] });
const sw = device({ id: 'sw', name: 'abc-sw-a' });
const swFile: FileAddresses = {
  files: [{ version_id: 'v1', name: 'abc-sw-a.pcc', loaded: true, created_at: '' }], reader: true,
  addresses: [
    { address: '192.168.1.1', prefix: 24, where: 'VLAN 222', line: 11, vdom: null, allows: '', file: 'abc-sw-a.pcc', version_id: 'v1', on_bench: true },
    { address: '198.51.100.11', prefix: 24, where: 'VLAN 310', line: 16, vdom: null, allows: '', file: 'abc-sw-a.pcc', version_id: 'v1', on_bench: false },
  ],
  managers: [{ first: '198.51.100.0', last: '198.51.100.255', text: '198.51.100.0/24 (manager)', line: 19, file: 'abc-sw-a.pcc' }],
  suggested: '198.51.100.11', reason: 'The only address its files give it outside the bench.',
  pc_address: '198.51.100.50', pc_allowed: true, route_hint: null,
};
const policy = { enable_real_device_writes: false, enable_real_device_firmware: false, allow_production_read_only: false,
  allow_production_deployments: false, require_separate_approver: false, firmware_require_separate_approver: true, locked: [] };

const paths = (d: Device, network: string | null) => [
  ...(network ? [{ via: 'network' as const, address: network, port: null, driver_id: d.driver_id, console: false, problem: null,
    capabilities: d.capabilities }] : []),
  { via: 'bench' as const, address: d.management_address, port: null, driver_id: d.driver_id, console: false, problem: null,
    capabilities: d.capabilities },
];

describe('after staging: each device at its network address and its bench address (D-125, D-135)', () => {
  it('shows both addresses, the one UNDM uses, and no move between the bench and the network', async () => {
    const { default: userEvent } = await import('@testing-library/user-event');
    const fwBoth = { ...fw, connection: { via: 'network' as const, address: '198.51.100.1', port: null, driver_id: fw.driver_id,
      capabilities: fw.capabilities, problem: null, answered: true, paths: paths(fw, '198.51.100.1') } };
    const calls = mockApi({ '/projects/p1': project(), '/projects/p1/devices': [fwBoth, sw], '/policy': policy,
      '/devices/sw/file-addresses': swFile,
      '/projects/p1/troubleshoot/check-all': [
        { device_id: 'fw', via: 'network', address: '198.51.100.1', state: 'answers', sent: 2, received: 2, port_open: true },
        { device_id: 'fw', via: 'bench', address: '192.168.1.99', state: 'no_answer', sent: 2, received: 0, port_open: false },
        { device_id: 'sw', via: 'bench', address: '192.168.1.1', state: 'answers', sent: 2, received: 2, port_open: true }] });
    renderAt('/systems/p1?tab=network');
    expect(await screen.findByText('How UNDM reaches this system')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Move to the network|Move back to the bench/ })).not.toBeInTheDocument();
    const table = await screen.findByRole('table', { name: 'Devices of this system in the network' });
    const fwRow = within(table).getByText('abc-fw').closest('tr')!;
    expect(within(fwRow).getAllByText('198.51.100.1').length).toBeGreaterThan(0);
    expect(within(fwRow).getByText('192.168.1.99')).toBeInTheDocument();
    expect(within(fwRow).getByText('Answered last')).toBeInTheDocument();
    expect(within(table).getByText('BFW')).toBeInTheDocument();  // its only firewall
    await userEvent.click(screen.getByRole('button', { name: 'Check all from this PC' }));
    expect(await within(fwRow).findByText('2/2 replies · port open')).toBeInTheDocument();
    expect(within(fwRow).getByText('0/2 replies · port closed')).toBeInTheDocument();
    expect(within(fwRow).getByText('Network')).toBeInTheDocument();
    expect(within(fwRow).getByText('Bench')).toBeInTheDocument();
    expect(calls.some((c) => c.url.includes('reached-via'))).toBe(false);
  });

  it('the addresses its files leave no doubt about are filled in by themselves (D-134)', async () => {
    const calls = mockApi({ '/projects/p1': project(), '/projects/p1/devices': [fw, sw], '/policy': policy,
      '/devices/sw/file-addresses': swFile,
      '/projects/p1/network-addresses/fill': [{ device_id: 'sw', name: 'abc-sw-a', address: '198.51.100.11',
        file: 'abc-sw-a.pcc', line: 16, reason: 'The only address its files give it outside the bench.' }] });
    renderAt('/systems/p1?tab=network');
    expect(await screen.findByText('UNDM filled in 1 network address from the devices\' files')).toBeInTheDocument();
    expect(screen.getByText(/abc-sw-a 198.51.100.11 \(abc-sw-a.pcc, line 16\)/)).toBeInTheDocument();
    expect(calls.filter((c) => c.url.endsWith('/network-addresses/fill') && c.init?.method === 'POST')).toHaveLength(1);
  });

  it('the network address is chosen from its file, with the file and line kept', async () => {
    const { default: userEvent } = await import('@testing-library/user-event');
    const calls = mockApi({ '/projects/p1': project(), '/projects/p1/devices': [fw, sw], '/policy': policy,
      '/devices/sw/file-addresses': swFile, '/devices/sw/network-address': { ...sw, network_address: '198.51.100.11' } });
    renderAt('/systems/p1?tab=network');
    await userEvent.click(await screen.findByRole('button', { name: 'Choose the network address of abc-sw-a from its file' }));
    const dialog = await screen.findByRole('dialog');
    expect(await within(dialog).findByText('suggested')).toBeInTheDocument();
    expect(within(dialog).getByText('abc-sw-a.pcc, line 16')).toBeInTheDocument();
    expect(within(dialog).getByText(/This PC's address towards it now/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Use 198.51.100.11' }));
    const put = calls.find((c) => c.url.endsWith('/devices/sw/network-address'));
    expect(JSON.parse(String(put?.init?.body))).toEqual({ address: '198.51.100.11', file: 'abc-sw-a.pcc', line: 16 });
  });

  it('the SSH window says where it opened and that it keeps its last message (D-136)', async () => {
    const { default: userEvent } = await import('@testing-library/user-event');
    const fwBoth = { ...fw, connection: { via: 'network' as const, address: '198.51.100.1', port: null, driver_id: fw.driver_id,
      capabilities: fw.capabilities, problem: null, paths: paths(fw, '198.51.100.1') } };
    mockApi({ '/projects/p1': project(), '/projects/p1/devices': [fwBoth], '/policy': policy,
      '/devices/fw/open-ssh': { command: 'ssh -p 22 admin@198.51.100.1', address: '198.51.100.1' } });
    renderAt('/systems/p1?tab=network');
    await userEvent.click(await screen.findByRole('button', { name: 'SSH window for abc-fw' }));
    expect(await screen.findByText(/SSH window opened for abc-fw at 198.51.100.1: type the password there. If the session ends, the window keeps its last message./))
      .toBeInTheDocument();
  });

  it('with network addresses, the production rules there and their start-up settings are said', async () => {
    mockApi({ '/projects/p1': project({ network_gateway_id: 'fw' }), '/projects/p1/devices': [fw], '/policy': policy });
    renderAt('/systems/p1?tab=network');
    expect(await screen.findByText('At their network addresses, the rules for production devices apply')).toBeInTheDocument();
    expect(screen.getByText(/without it UNDM uses the bench address/)).toBeInTheDocument();
    // D-142: named as in Settings → Safety, where they are shown with how to turn them on.
    expect(screen.getByText(/“Plans on production devices” and Real-device changes/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Settings → Safety' })).toHaveAttribute('href', '/settings?tab=safety');
  });

  it('the device menu shows both addresses and keeps changes available', async () => {
    const { default: userEvent } = await import('@testing-library/user-event');
    const both = { ...sw, network_address: '198.51.100.11',
      connection: { via: 'network' as const, address: '198.51.100.11', port: null, driver_id: sw.driver_id,
        capabilities: sw.capabilities, problem: null, paths: paths(sw, '198.51.100.11') } };
    mockApi({ '/projects/p1': project(), '/projects/p1/devices': [both] });
    renderAt('/systems/p1');
    const table = await screen.findByRole('table');
    const actions = () => within(table).findByRole('button', { name: 'Actions for abc-sw-a' });
    await userEvent.click(await actions());
    let menu = await screen.findByRole('menu', {}, { timeout: 1500 }).catch(() => null);
    // Under the parallel suite the page can still re-render as its data arrives, and a click
    // during that is lost: click once more only when no menu exists at all (never on one opening).
    if (!menu && !document.querySelector('[role=menu]')) await userEvent.click(await actions());
    menu ??= await screen.findByRole('menu');
    expect(within(menu).getByText('Network 198.51.100.11 · bench 192.168.1.1')).toBeInTheDocument();
    expect(within(menu).getByText('Open web page').closest('a')).toHaveAttribute('href', 'https://198.51.100.11');
    // D-145: a shorter menu that fits the window and scrolls inside itself; the addresses are
    // copied on the device page.
    for (const gone of ['Copy network address', 'Copy bench address', 'Wait until it answers', 'Files and compare', 'Device log']) {
      expect(within(menu).queryByText(gone)).not.toBeInTheDocument();
    }
    expect(menu).toHaveStyle({ overflowY: 'auto' });
    expect(within(menu).getByText('Restart…').closest('button')).toBeEnabled();
    // D-141, D-144: a new unit is staged in Stage a system; a configured one (a live site) gets
    // its new configuration the way its model takes it.
    expect(within(menu).getByText('Stage it in Stage a system…').closest('a')).toHaveAttribute('href', '/stage/p1?step=3#device-sw');
    expect(within(menu).getByText('Load a new configuration…').closest('a')).toHaveAttribute('href', '/devices/sw/reload');
    expect(within(menu).queryByText(/On the bench only/)).not.toBeInTheDocument();
  });
});
