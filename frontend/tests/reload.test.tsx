import { screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import type { ConfigVersion, Device } from '../src/types/api';
import { mockApi, renderAt } from './render';

/** A new configuration on a staged device, e.g. on a live site (D-144). Fictional names and
 *  RFC 5737 addresses; nothing real. */
const device = (over: Partial<Device>): Device => ({
  id: 'fw', project_id: 'p1', name: 'abc-fw-1', manufacturer: 'Fortinet', product_family: '', model: 'FortiGate-101F',
  hardware_revision: '', category: 'firewall', role: 'FortiGate 101F', os_family: 'FortiOS', firmware_version: '',
  management_address: '192.168.1.99', management_protocol: 'ssh', management_port: null, management_vrf: '', site: '',
  rack_location: '', driver_id: 'ssh.fortinet.fortios', credential_ref_id: 'c1', environment: 'lab',
  provisioning_status: 'planned', deployment_status: 'in_sync', notes: '', tags: [], intent: null, observed_facts: null,
  facts_retrieved_at: null, last_connection_at: null, last_backup_at: null, last_deployment_at: null,
  locked_by_deployment_id: null, bootstrap_profile: null, network_address: '198.51.100.1',
  capabilities: ['supports_ssh', 'supports_configuration_apply', 'supports_configuration_replace', 'supports_first_login_setup'],
  created_at: '', updated_at: '', ...over,
});
const report = (mode: 'merge' | 'replace') => ({ file_type: mode === 'replace' ? 'full_backup' : 'cli_script', summary: 'A file',
  apply_mode: mode, facts: {}, notes: [], problems: [], blocked_reason: '', secret_slots: [], missing_settings: [] });
const file = (id: string, deviceId: string, kind: ConfigVersion['kind'], reference: string, mode: 'merge' | 'replace' | null) => ({
  id, device_id: deviceId, kind, sha256: 'a'.repeat(64), platform: '', template_version: '', verification: 'unverified',
  reference, created_by: 't', created_at: '2026-12-01T10:00:00Z', inspection: mode ? report(mode) : null });
const writesOn = { enable_real_device_writes: true, enable_real_device_firmware: false, allow_production_read_only: false,
  allow_production_deployments: false, require_separate_approver: false, firmware_require_separate_approver: true, locked: [] };
const driver = (driver_id: string, reload_notes: string[], reload_network_note = '') => ({ driver_id, vendor: '', platform: '',
  os_family: '', description: '', simulated: false, capabilities: [], maturity: 'experimental', transport: 'ssh', notes: [],
  reload_notes, reload_network_note });
const defaults = { firewall: { login: 'c1', login_after: 'c2', tunnel_key: null }, blackbox: { login: 'c1', login_after: 'c3' },
  aruba: { login: 'c1', current: null }, modem: { login: 'c1' } };
const project = { id: 'p1', name: 'Site 41', description: '', site: '', purpose: '', created_at: '', updated_at: '',
  certificate_subject: null, staged_at: '2026-12-01T09:00:00Z', staged_by: 't', network_gateway_id: 'fw' };

describe('a new configuration on a staged device (D-144)', () => {
  it('a FortiGate: its base file, then its site file, no first login, and the finished system stays finished', async () => {
    const { default: userEvent } = await import('@testing-library/user-event');
    const fw = device({});
    const calls = mockApi({
      '/devices/fw': fw, '/projects/p1': project, '/policy': writesOn, '/settings/defaults': defaults,
      '/drivers': [driver('ssh.fortinet.fortios', ['Base file, then site file.'], 'At its network address the plan may stop after the base step.')],
      '/devices/fw/configs': [file('bk', 'fw', 'backup', 'backup', 'replace'), file('site', 'fw', 'imported', 'site.txt', 'merge'),
        file('base', 'fw', 'imported', 'base.conf', 'replace')],
      '/configs/base': file('base', 'fw', 'imported', 'base.conf', 'replace'),
      '/configs/site': file('site', 'fw', 'imported', 'site.txt', 'merge'),
      '/projects/p1/staging-plans': { staging_id: 'sp9', steps: [{ id: 'd1', state: 'awaiting_approval' }] },
    });
    const view = renderAt('/devices/fw/reload');
    expect(await screen.findByRole('heading', { name: 'Load a new configuration · abc-fw-1' })).toBeInTheDocument();
    expect(screen.getByText('Base file, then site file.')).toBeInTheDocument();
    // On a live site: which address, which setting, and its model's caution.
    expect(await screen.findByText(/UNDM tries its network address \(198.51.100.1\) first/)).toBeInTheDocument();
    expect(screen.getByText('At its network address the plan may stop after the base step.')).toBeInTheDocument();
    expect(screen.queryByLabelText(/New unit: start with the first login/)).not.toBeInTheDocument();
    const base = screen.getByRole('combobox', { name: 'Step 1 · base file' }) as HTMLInputElement;
    await vi.waitFor(() => expect(base.value).toMatch(/^base.conf/));
    const make = screen.getByRole('button', { name: 'Make the plan' });
    await vi.waitFor(() => expect(make).toBeEnabled());
    await userEvent.click(make);
    await vi.waitFor(() => expect(calls.some((c) => c.url === '/api/projects/p1/staging-plans')).toBe(true));
    const sent = JSON.parse(String(calls.find((c) => c.url === '/api/projects/p1/staging-plans')!.init!.body));
    expect(sent).toMatchObject({ device_id: 'fw', base_version_id: 'base', site_version_id: 'site',
      credential_after_ref_id: 'c2', first_login: false, reopen_system: false });
    view.unmount();
  });

  it('where it runs: bench address only is sent and said, and the network address is not tried (D-146)', async () => {
    const { default: userEvent } = await import('@testing-library/user-event');
    const calls = mockApi({
      '/devices/fw': device({}), '/projects/p1': project, '/policy': writesOn, '/settings/defaults': defaults, '/drivers': [],
      '/devices/fw/configs': [file('site', 'fw', 'imported', 'site.txt', 'merge'), file('base', 'fw', 'imported', 'base.conf', 'replace')],
      '/configs/base': file('base', 'fw', 'imported', 'base.conf', 'replace'), '/configs/site': file('site', 'fw', 'imported', 'site.txt', 'merge'),
      '/projects/p1/staging-plans': { staging_id: 'sp9', steps: [{ id: 'd1', state: 'awaiting_approval' }] },
    });
    renderAt('/devices/fw/reload');
    const group = await screen.findByRole('radiogroup', { name: 'Where it runs' });
    expect(within(group).getByRole('radio', { name: /Network address first/ })).toBeChecked();
    await userEvent.click(within(group).getByRole('radio', { name: /Bench address only/ }));
    expect(await screen.findByText(/UNDM uses its bench address \(192.168.1.99\) and nothing else/)).toBeInTheDocument();
    expect(screen.queryByText(/UNDM tries its network address/)).not.toBeInTheDocument();
    const make = screen.getByRole('button', { name: 'Make the plan' });
    await vi.waitFor(() => expect(make).toBeEnabled());
    await userEvent.click(make);
    await vi.waitFor(() => expect(calls.some((c) => c.url === '/api/projects/p1/staging-plans')).toBe(true));
    const sent = JSON.parse(String(calls.find((c) => c.url === '/api/projects/p1/staging-plans')!.init!.body));
    expect(sent.via).toBe('bench');
  });

  it('a FortiGate without its login after loading waits and says why', async () => {
    mockApi({
      '/devices/fw': device({ network_address: null }), '/projects/p1': project, '/policy': writesOn, '/drivers': [],
      '/settings/defaults': { ...defaults, firewall: { login: 'c1', login_after: null, tunnel_key: null } },
      '/devices/fw/configs': [file('site', 'fw', 'imported', 'site.txt', 'merge'), file('base', 'fw', 'imported', 'base.conf', 'replace')],
      '/configs/base': file('base', 'fw', 'imported', 'base.conf', 'replace'), '/configs/site': file('site', 'fw', 'imported', 'site.txt', 'merge'),
    });
    renderAt('/devices/fw/reload');
    const make = await screen.findByRole('button', { name: 'Make the plan' });
    await vi.waitFor(() => expect(make).toHaveAccessibleDescription(/Choose the login after loading for abc-fw-1/));
    expect(make).toBeDisabled();
    // Without a network address there is nothing to choose.
    expect(screen.queryByRole('radiogroup', { name: 'Where it runs' })).not.toBeInTheDocument();
  });

  it('a Black Box: one complete file as one plan for it', async () => {
    const { default: userEvent } = await import('@testing-library/user-event');
    const bb = device({ id: 'bb', name: 'abc-tetra-1', manufacturer: 'Black Box', model: 'LIG1014A', category: 'switch',
      role: 'Black Box LIG1014A', driver_id: 'ssh.blackbox.lig1014a', network_address: null,
      capabilities: ['supports_ssh', 'supports_configuration_apply', 'supports_configuration_replace'] });
    const calls = mockApi({
      '/devices/bb': bb, '/projects/p1': project, '/policy': writesOn, '/settings/defaults': defaults,
      '/drivers': [driver('ssh.blackbox.lig1014a', ['Its complete file replaces its configuration and it restarts.'])],
      '/devices/bb/configs': [file('f1', 'bb', 'imported', 'tetra.txt', 'replace')],
      '/configs/f1': file('f1', 'bb', 'imported', 'tetra.txt', 'replace'),
      '/projects/p1/deployments': { id: 'dep7', state: 'awaiting_approval' },
    });
    renderAt('/devices/bb/reload');
    expect(await screen.findByText('Its complete file replaces its configuration and it restarts.')).toBeInTheDocument();
    const make = await screen.findByRole('button', { name: 'Make the plan' });
    await vi.waitFor(() => expect(make).toBeEnabled());
    await userEvent.click(make);
    await vi.waitFor(() => expect(calls.some((c) => c.url === '/api/projects/p1/deployments' && c.init?.method === 'POST')).toBe(true));
    const sent = JSON.parse(String(calls.find((c) => c.url === '/api/projects/p1/deployments')!.init!.body));
    expect(sent).toMatchObject({ device_ids: ['bb'], apply_mode: 'replace', config_versions: { bb: 'f1' }, credentials_after: { bb: 'c3' } });
  });

  it('a 2930F says its untested TFTP caution; a modem read only at its network address says its console cable', async () => {
    const sw = device({ id: 'sw', name: 'abc-BhDmz-1', manufacturer: 'Aruba', model: '2930F', category: 'switch',
      role: 'Aruba 2930F (OOBM port 2)', driver_id: 'ssh.aruba.aos_switch', network_address: null });
    mockApi({ '/devices/sw': sw, '/projects/p1': project, '/policy': writesOn, '/devices/sw/configs': [],
      '/drivers': [driver('ssh.aruba.aos_switch', ['Not yet tried on a staged switch: no tftp client.'])] });
    const view = renderAt('/devices/sw/reload');
    expect(await screen.findByText('Not yet tried on a staged switch: no tftp client.')).toBeInTheDocument();
    view.unmount();
    const modem = device({ id: 'm1', name: 'abc-modem-1', manufacturer: 'Nokia', model: '7705 SAR-Hmc', category: 'router',
      role: 'Nokia 7705 SAR-Hmc (modem)', driver_id: 'console.nokia.sar', network_address: '198.51.100.7',
      capabilities: ['supports_serial_console', 'supports_configuration_apply'] });
    mockApi({ '/devices/m1': modem, '/projects/p1': project, '/policy': writesOn, '/devices/m1/configs': [], '/drivers': [] });
    renderAt('/devices/m1/reload');
    expect(await screen.findByText(/its file goes over its console cable, so connect the cable to this PC/)).toBeInTheDocument();
  });

  it('the modem: its network address first over SSH, or its console cable only (D-156)', async () => {
    const { default: userEvent } = await import('@testing-library/user-event');
    const way = (via: 'network' | 'bench', over: object) => ({ via, address: '', port: null, driver_id: '', console: false,
      problem: null, capabilities: [], ...over });
    const modem = device({ id: 'm1', name: 'abc-modem-1', manufacturer: 'Nokia', model: '7705 SAR-Hmc', category: 'router',
      role: 'Nokia 7705 SAR-Hmc (modem)', driver_id: 'console.nokia.sar', network_address: '198.51.100.7', management_address: '',
      capabilities: ['supports_serial_console', 'supports_configuration_apply'],
      connection: { via: 'network', address: '198.51.100.7', port: null, driver_id: 'ssh.nokia.sar', problem: null,
        capabilities: ['supports_ssh', 'supports_configuration_apply'], paths: [
          way('network', { address: '198.51.100.7', driver_id: 'ssh.nokia.sar', capabilities: ['supports_ssh', 'supports_configuration_apply'] }),
          way('bench', { driver_id: 'console.nokia.sar', console: true, capabilities: ['supports_serial_console', 'supports_configuration_apply'] }),
        ] } });
    mockApi({ '/devices/m1': modem, '/projects/p1': project, '/policy': writesOn, '/devices/m1/configs': [],
      '/drivers': [driver('console.nokia.sar', ['Its file is loaded over its console cable or over SSH.'],
        'Over SSH, UNDM refuses a file that gives the interface it reaches the modem through another address.')] });
    const view = renderAt('/devices/m1/reload');
    expect(await screen.findByText(/UNDM tries its network address \(198.51.100.7\) first, over SSH/)).toBeInTheDocument();
    expect(screen.getByText(/Otherwise UNDM uses its console cable, if it is connected to this PC/)).toBeInTheDocument();
    expect(screen.getByText(/refuses a file that gives the interface it reaches the modem through another address/)).toBeInTheDocument();
    expect(screen.queryByText(/is read only/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('radio', { name: /Console cable only/ }));
    expect(await screen.findByText(/UNDM uses its console cable and nothing else/)).toBeInTheDocument();
    view.unmount();
    // A network driver that only reads: nothing to choose, its file goes over the cable.
    const reads = { ...modem, connection: { ...modem.connection!, paths: modem.connection!.paths!.map((p) =>
      p.via === 'network' ? { ...p, capabilities: ['supports_ssh'] } : p) } };
    mockApi({ '/devices/m1': reads, '/projects/p1': project, '/policy': writesOn, '/devices/m1/configs': [], '/drivers': [] });
    renderAt('/devices/m1/reload');
    expect(await screen.findByText(/is read only: its file goes over its console cable/)).toBeInTheDocument();
    expect(screen.queryByRole('radio', { name: /Console cable only/ })).not.toBeInTheDocument();
  });

  it('the BBU: download, load it in its portal, then record it again in order', async () => {
    const { default: userEvent } = await import('@testing-library/user-event');
    const bbu = device({ id: 'b1', name: 'abc-bbu-1', manufacturer: 'Nokia', model: 'FSMF', category: 'other',
      role: 'Nokia Flexi BBU (FSMF)', driver_id: 'guided.nokia.flexi', credential_ref_id: null, network_address: null,
      management_address: '192.0.2.129', capabilities: ['supports_guided_staging'] });
    const step = (key: string, kind: string, note_label: string) => ({ key, title: key, detail: `${key} detail`, kind, note_label,
      done_by: 'tester', done_at: '2026-12-01T09:00:00Z', note: 'ok', file_name: key === 'scf' ? 'old_scf.xml' : null, file_sha256: null });
    const guided = { procedure: 'flexi_bbu', title: 'Flexi BBU', steps: [step('portal', 'check', ''), step('software', 'software', 'Where'),
      step('scf', 'file', 'Where in the portal, and what it reported'), step('state', 'manual', 'What the portal shows')] };
    const calls = mockApi({ '/devices/b1': bbu, '/projects/p1': project, '/devices/b1/guided': guided, '/drivers': [],
      '/devices/b1/configs': [file('v2', 'b1', 'imported', 'new_scf.xml', null)],
      '/devices/b1/guided/scf': guided, '/devices/b1/guided/state': guided });
    renderAt('/devices/b1/reload');
    expect(await screen.findByRole('heading', { name: 'Load a new SCF · abc-bbu-1' })).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: 'Download the SCF' })).toHaveAttribute('href', '/api/devices/b1/guided-file/v2');
    await userEvent.type(screen.getByLabelText('Where in the portal, and what it reported'), 'Commissioning; activated');
    await userEvent.type(screen.getByLabelText('What the portal shows'), 'On air, no alarms');
    await userEvent.click(screen.getByRole('button', { name: 'Record the new SCF' }));
    await vi.waitFor(() => expect(calls.filter((c) => c.url.includes('/guided/')).length).toBe(3));
    const order = calls.filter((c) => c.url.includes('/guided/')).map((c) => `${c.init?.method} ${c.url}`);
    expect(order).toEqual(['DELETE /api/devices/b1/guided/scf', 'POST /api/devices/b1/guided/scf', 'POST /api/devices/b1/guided/state']);
    const scf = JSON.parse(String(calls.find((c) => c.url === '/api/devices/b1/guided/scf' && c.init?.method === 'POST')!.init!.body));
    expect(scf).toMatchObject({ note: 'Commissioning; activated', version_id: 'v2' });
  });

  it('the menu of a team device offers both: stage it, or load a new configuration', async () => {
    const { default: userEvent } = await import('@testing-library/user-event');
    mockApi({ '/projects/p1': project, '/projects/p1/devices': [device({})] });
    renderAt('/systems/p1');
    const table = await screen.findByRole('table');
    await userEvent.click(await within(table).findByRole('button', { name: 'Actions for abc-fw-1' }));
    expect(await screen.findByRole('menuitem', { name: 'Load a new configuration…', hidden: true })).toHaveAttribute('href', '/devices/fw/reload');
    expect(screen.getByRole('menuitem', { name: 'Stage it in Stage a system…', hidden: true })).toBeInTheDocument();
  });
});
