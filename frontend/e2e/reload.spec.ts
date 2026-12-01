import { expect, test } from '@playwright/test';

/** A new configuration on staged devices, from their menu (D-144): the FortiGate's base file then
 *  its site file, and the Black Box's one file. Simulated devices and SYNTHETIC files; fictional
 *  names and RFC 5737 addresses. The finished system stays finished. */
const BASE = `#config-version=FG101F-7.2.7-FW-build1577-240131:opmode=0:vdom=1:user=admin
#conf_file_ver=1234567890
#buildno=1577
#global_vdom=1

config global
config system global
    set hostname "e2e-fw-base"
end
end
`;
const SITE = `config global
  config system global
    set hostname "e2e-fw-site"
  end
end
`;
const BLACKBOX = 'hostname e2e-bbsw01\nvlan 1001\n!\ninterface vlan 1\n ip address 192.0.2.1 255.255.255.0\n!\nend\n';

test('a staged FortiGate and Black Box get a new configuration from their menu', async ({ page, request }) => {
  const id = String(Date.now()).slice(-6);
  const p = await (await request.post('/api/projects', { data: { name: `E2E reload ${id}`, purpose: 'Staging' } })).json();
  const add = async (data: Record<string, unknown>) => (await request.post(`/api/projects/${p.id}/devices`, { data })).json();
  const fw = await add({ name: `e2e-${id}-fw`, manufacturer: 'Fortinet', model: 'FortiGate-101F', category: 'firewall',
    os_family: 'FortiOS', driver_id: 'mock.fortinet.fortios', environment: 'simulated', role: 'FortiGate 101F',
    management_address: '192.0.2.99' });
  const bb = await add({ name: `e2e-${id}-bb`, manufacturer: 'Black Box', model: 'LIG1014A', category: 'switch',
    driver_id: 'mock.blackbox.switch', environment: 'simulated', role: 'Black Box LIG1014A', management_address: '192.0.2.1' });
  const imp = async (deviceId: string, filename: string, text: string) =>
    (await request.post(`/api/devices/${deviceId}/configs/import`, { data: { filename, text } })).json();
  const base = await imp(fw.id, `base_${id}.conf`, BASE);
  const site = await imp(fw.id, `site_${id}.txt`, SITE);
  const bbFile = await imp(bb.id, `tetra_${id}.txt`, BLACKBOX);

  // Staged and finished first, as on a live site.
  const run = async (stagingId: string) => {
    await request.post(`/api/staging-plans/${stagingId}/approve`, { data: {} });
    await request.post(`/api/staging-plans/${stagingId}/execute?background=false`);
  };
  await run((await (await request.post(`/api/projects/${p.id}/staging-plans`, { data: {
    device_id: fw.id, base_version_id: base.id, site_version_id: site.id } })).json()).staging_id);
  await run((await (await request.post(`/api/projects/${p.id}/device-staging`, { data: {
    device_id: bb.id, steps: [{ kind: 'configuration', version_id: bbFile.id }] } })).json()).staging_id);
  expect((await request.post(`/api/projects/${p.id}/finish`, { data: { device_ids: [fw.id, bb.id] } })).ok()).toBe(true);
  // Staging names each device after its file's hostname.
  const nameOf = async (deviceId: string) => (await (await request.get(`/api/devices/${deviceId}`)).json()).name as string;
  fw.name = await nameOf(fw.id);
  bb.name = await nameOf(bb.id);

  // The FortiGate: its menu → Load a new configuration… → base, then site → one approval.
  await page.goto(`/systems/${p.id}`);
  await page.getByRole('button', { name: `Actions for ${fw.name}` }).click();
  await page.getByRole('menuitem', { name: 'Load a new configuration…' }).click();
  await expect(page.getByRole('heading', { name: `Load a new configuration · ${fw.name}` })).toBeVisible();
  await expect(page.getByRole('combobox', { name: 'Step 1 · base file' })).toHaveValue(new RegExp(`^base_${id}.conf`));
  await expect(page.getByRole('combobox', { name: 'Step 2 · site file' })).toHaveValue(new RegExp(`^site_${id}.txt`));
  await page.getByRole('button', { name: 'Make the plan' }).click();
  await page.getByRole('button', { name: 'Approve and run…' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Approve and run', exact: true }).click();
  await expect(page.getByText('Every step succeeded')).toBeVisible({ timeout: 30_000 });
  expect((await (await request.get(`/api/projects/${p.id}`)).json()).staged_at).toBeTruthy();

  // The Black Box: one file, one plan.
  await page.goto(`/systems/${p.id}`);
  await page.getByRole('button', { name: `Actions for ${bb.name}` }).click();
  await page.getByRole('menuitem', { name: 'Load a new configuration…' }).click();
  await expect(page.getByRole('heading', { name: `Load a new configuration · ${bb.name}` })).toBeVisible();
  await page.getByRole('button', { name: 'Make the plan' }).click();
  await page.getByRole('button', { name: 'Approve and run…' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Approve and run', exact: true }).click();
  await expect(page.getByText('Plan succeeded')).toBeVisible({ timeout: 30_000 });
  expect((await (await request.get(`/api/projects/${p.id}`)).json()).staged_at).toBeTruthy();
});
