import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import type { Device, Project } from '../src/types/api';
import { mockApi, renderAt } from './render';

/** D-139: wherever a device has no file, the ways to get one are right there; a plan says what
 *  it still needs before the click. Fictional names; nothing is sent to any device. */
const device = (over: Partial<Device>): Device => ({
  id: 'd1', project_id: 'p1', name: 'abc-modem', manufacturer: 'Nokia', product_family: '', model: '7705 SAR-Hmc',
  hardware_revision: '', category: 'router', role: 'Nokia 7705 SAR-Hmc (modem)', os_family: 'SR OS', firmware_version: '',
  management_address: '', management_protocol: 'serial', management_port: null, management_vrf: '',
  site: '', rack_location: '', driver_id: 'console.nokia.sar', credential_ref_id: 'c1', environment: 'lab',
  provisioning_status: 'bootstrapped', deployment_status: 'never_deployed', notes: '', tags: [], intent: null,
  observed_facts: null, facts_retrieved_at: null, last_connection_at: null, last_backup_at: null,
  last_deployment_at: null, locked_by_deployment_id: null, bootstrap_profile: null,
  capabilities: ['supports_serial_console', 'supports_configuration_apply'], created_at: '', updated_at: '',
  ...over,
});
const project = (over: Partial<Project> = {}): Project => ({
  id: 'p1', name: 'Practice B007z41', description: '', site: '', purpose: '', created_at: '', updated_at: '',
  zone: 41, system_id: 'B007', network_gateway_id: null, ...over,
});
const policy = (writes: boolean) => ({ enable_real_device_writes: writes, enable_real_device_firmware: false,
  allow_production_read_only: false, allow_production_deployments: false, require_separate_approver: false,
  firmware_require_separate_approver: true, locked: [] });
const modem = device({});
const bbu = device({ id: 'b1', name: 'abc-bbu', model: 'FSMF', category: 'other', role: 'Nokia Flexi BBU (FSMF)',
  driver_id: 'guided.nokia.flexi', capabilities: ['supports_guided_staging'], management_address: '192.168.255.129' });

describe('a missing file (D-139)', () => {
  it('New plan offers Generate from the team template for the modem, and the button says what is missing', async () => {
    const { default: userEvent } = await import('@testing-library/user-event');
    const calls = mockApi({ '/projects': [project()], '/projects/p1': project(), '/projects/p1/devices': [modem, bbu],
      '/devices/d1/configs': [], '/templates': [{ role: 'modem' }], '/policy': policy(true),
      '/projects/p1/generate-files': [{ role: 'modem', device_id: 'd1', version_id: 'v9', filename: 'modem.cfg', template_version: '1', verified_zone: null }] });
    renderAt('/plans/new?system=p1&devices=d1');
    expect(await screen.findByText('No file yet for abc-modem.')).toBeInTheDocument();
    const check = screen.getByRole('button', { name: 'Check and preview' });
    expect(check).toBeDisabled();
    expect(check).toHaveAccessibleDescription('Choose or make a file for abc-modem (in its row).');
    // The BBU is staged by hand: it cannot be ticked, and says why.
    expect(screen.getByLabelText('Include abc-bbu')).toBeDisabled();
    expect(screen.getByText(/abc-bbu is staged by hand in its portal/)).toBeInTheDocument();
    await userEvent.click(await screen.findByRole('button', { name: "Generate from the team's template (zone 41, B007)" }));
    await vi.waitFor(() => {
      const post = calls.find((c) => c.url === '/api/projects/p1/generate-files');
      expect(JSON.parse(String(post?.init?.body))).toEqual({ assignments: { modem: 'd1' } });
    });
  });

  it('without the zone, New plan links to where it is set', async () => {
    mockApi({ '/projects': [project({ zone: null })], '/projects/p1': project({ zone: null }), '/projects/p1/devices': [modem],
      '/devices/d1/configs': [], '/templates': [{ role: 'modem' }], '/policy': policy(true) });
    renderAt('/plans/new?system=p1&devices=d1');
    const button = await screen.findByRole('button', { name: "Generate from the team's template" });
    expect(button).toBeDisabled();
    await vi.waitFor(() => expect(button).toHaveAccessibleDescription("Set the system's zone first."));
    expect(screen.getByRole('link', { name: 'Set it in Stage a system, step 1' })).toBeInTheDocument();
  });

  it("the BBU's Files tab offers the team's template and Import, and no Intended settings", async () => {
    mockApi({ '/devices/b1': bbu, '/projects/p1': project(), '/projects/p1/devices': [modem, bbu], '/devices/b1/configs': [],
      '/templates': [{ role: 'bbu_scf' }] });
    renderAt('/devices/b1?tab=files');
    expect(await screen.findByRole('button', { name: "Generate from the team's template (zone 41, B007)" })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Import a file…' })).toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: 'Intended settings' })).not.toBeInTheDocument();
    expect(screen.getByText(/No file yet: generate it from the team's template or import one/)).toBeInTheDocument();
  });

  it('a real device with its file waits for the safety switch, and says so', async () => {
    const v = { id: 'v1', device_id: 'd1', kind: 'imported', sha256: 'ab'.repeat(32), platform: 'sros_sar', template_version: '1',
      verification: 'generated_from_team_template', reference: 'modem.cfg', created_by: 'tester', created_at: '2026-12-01T09:00:00Z',
      text: '', inspection: { file_type: 'cli_script', summary: 'modem file', apply_mode: 'merge', facts: {}, notes: [], problems: [], blocked_reason: '' } };
    mockApi({ '/projects': [project()], '/projects/p1': project(), '/projects/p1/devices': [modem],
      '/devices/d1/configs': [v], '/configs/v1': v, '/templates': [{ role: 'modem' }], '/policy': policy(false) });
    renderAt('/plans/new?system=p1&devices=d1');
    expect(await screen.findByDisplayValue(/^modem\.cfg · made from the team's template · /)).toBeInTheDocument();
    const check = screen.getByRole('button', { name: 'Check and preview' });
    await vi.waitFor(() => expect(check).toHaveAccessibleDescription('Real-device changes are off: turn them on below, or make a dry run.'));
    expect(screen.getByRole('button', { name: /Turn .*on/ })).toBeInTheDocument();  // the switch, in place
  });
});
