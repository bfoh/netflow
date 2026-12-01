import { screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import type { Device, Project } from '../src/types/api';
import { mockApi, renderAt } from './render';

/** Stage a system, step 1 (D-140): each card says which team device it is, lets the two 2930F
 *  be swapped, and makes its device's file right there. Fictional names; nothing is sent. */
const sw = (over: Partial<Device>): Device => ({
  id: 's1', project_id: 'p1', name: 'abc-bench-1', manufacturer: 'Aruba', product_family: '', model: '2930F',
  hardware_revision: '', category: 'switch', role: '', os_family: 'ArubaOS-Switch', firmware_version: '',
  management_address: '192.168.1.1', management_protocol: 'ssh', management_port: null, management_vrf: '',
  site: '', rack_location: '', driver_id: 'ssh.aruba.aos_switch', credential_ref_id: null, environment: 'lab',
  provisioning_status: 'planned', deployment_status: 'never_deployed', notes: '', tags: [], intent: null,
  observed_facts: null, facts_retrieved_at: null, last_connection_at: null, last_backup_at: null,
  last_deployment_at: null, locked_by_deployment_id: null, bootstrap_profile: null,
  capabilities: ['supports_ssh', 'supports_configuration_apply'], created_at: '', updated_at: '', ...over,
});
const project: Project = { id: 'p1', name: 'Practice B007z41', description: '', site: '', purpose: '', created_at: '',
  updated_at: '', zone: 41, system_id: 'B007', network_gateway_id: null };
const bench = sw({});
const dmz = sw({ id: 's2', name: 'abc-BhDmz-1' });

describe('Stage a system, step 1 (D-140)', () => {
  it("the BH-DMZ switch is in its own card, and each card makes its device's file", async () => {
    const { default: userEvent } = await import('@testing-library/user-event');
    const calls = mockApi({ '/projects/p1': project, '/projects/p1/devices': [bench, dmz], '/projects/p1/staging-plans': [],
      '/devices/s1/configs': [], '/devices/s2/configs': [], '/templates': [{ role: 'bhdmz' }, { role: 'lte' }],
      '/projects/p1/generate-files': [{ role: 'bhdmz', device_id: 's2', version_id: 'v1', filename: 'bhdmz.pcc', template_version: '1', verified_zone: 41 }] });
    renderAt('/stage/p1?step=0');
    const card = (await screen.findByRole('heading', { name: 'BH-DMZ switch · Aruba 2930F (OOBM port 2)' })).closest('.mantine-Card-root') as HTMLElement;
    expect(within(card).getByRole('link', { name: 'abc-BhDmz-1' })).toBeInTheDocument();
    expect(within(card).getByText(/BH-DMZ switch \(2930F, OOBM port 2\)/)).toBeInTheDocument();
    expect(within(card).getByText('No file yet.')).toBeInTheDocument();
    await userEvent.click(within(card).getByRole('button', { name: "Generate from the team's template (zone 41)" }));
    await vi.waitFor(() => {
      const post = calls.find((c) => c.url === '/api/projects/p1/generate-files');
      expect(JSON.parse(String(post?.init?.body))).toEqual({ assignments: { bhdmz: 's2' } });
    });
    expect(screen.getByRole('heading', { name: 'LTE switch · Aruba 2930F (OOBM port 3)' })).toBeInTheDocument();
  });

  it('Which device swaps the two 2930F between their roles', async () => {
    const { default: userEvent } = await import('@testing-library/user-event');
    const calls = mockApi({ '/projects/p1': project, '/projects/p1/devices': [bench, dmz], '/projects/p1/staging-plans': [],
      '/devices/s1/configs': [], '/devices/s2/configs': [], '/templates': [], '/devices/s1': bench, '/devices/s2': dmz });
    renderAt('/stage/p1?step=0');
    const card = (await screen.findByRole('heading', { name: 'BH-DMZ switch · Aruba 2930F (OOBM port 2)' })).closest('.mantine-Card-root') as HTMLElement;
    await userEvent.click(within(card).getByRole('combobox', { name: 'Which device' }));
    await userEvent.click((await screen.findAllByRole('option', { name: /abc-bench-1/, hidden: true }))[0]);
    await vi.waitFor(() => {
      const patches = calls.filter((c) => c.init?.method === 'PATCH').map((c) => [c.url, JSON.parse(String(c.init?.body))]);
      expect(patches).toEqual([
        ['/api/devices/s1', { role: 'Aruba 2930F (OOBM port 2)' }],
        ['/api/devices/s2', { role: 'Aruba 2930F (OOBM port 3)' }],
      ]);
    });
  });
});
