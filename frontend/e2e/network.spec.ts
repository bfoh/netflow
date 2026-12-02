import { expect, test } from '@playwright/test';

/** After staging (D-125, D-135): each device of a practice system is reached at its network address
 *  and at its bench address, the network address first; nothing is moved between the two.
 *  Simulated devices only; fictional names and RFC 5737 addresses. */
test('a practice system is reached at its network addresses and keeps its bench addresses', async ({ page, request }) => {
  const tag = Math.random().toString(36).slice(2, 8);
  const json = async (r: Awaited<ReturnType<typeof request.post>>) => {
    if (!r.ok()) throw new Error(`${r.url()} → ${r.status()} ${await r.text()}`);
    return r.json();
  };
  const project = await json(await request.post('/api/projects', { data: { name: `Practice B009 ${tag}` } }));
  const add = (body: Record<string, unknown>) => request.post(`/api/projects/${project.id}/devices`, { data: { environment: 'simulated', ...body } });
  const fw = await json(await add({ name: `abc-fw-${tag}`, manufacturer: 'Fortinet', model: 'FortiGate-101F', category: 'firewall',
    driver_id: 'mock.fortinet.fortios', management_address: '192.168.1.99' }));
  const sw = await json(await add({ name: `abc-sw-${tag}`, manufacturer: 'Aruba', model: '2930F', category: 'switch',
    driver_id: 'mock.aruba.aos_switch', management_address: '192.168.1.1' }));
  await json(await request.post(`/api/devices/${sw.id}/configs/import`, { data: { filename: `abc-sw-${tag}.pcc`, text:
    '; JL260A Configuration Editor; Created on release #WC.16.10.0025\nhostname "abc-sw"\nvlan 222\n   name "OOBM"\n'
    + '   untagged 2\n   ip address 192.168.1.1 255.255.255.0\n   exit\nvlan 310\n   tagged 49\n'
    + '   ip address 198.51.100.11 255.255.255.0\n   exit\n' } }));
  await json(await request.put(`/api/devices/${fw.id}/network-address`, { data: { address: '198.51.100.1' } }));

  await page.goto(`/systems/${project.id}?tab=network`);
  await expect(page.getByRole('heading', { name: 'How UNDM reaches this system' })).toBeVisible();
  await expect(page.getByRole('button', { name: /Move to the network/ })).toHaveCount(0);
  // The switch's network address, chosen from its file (UNDM may have filled it in already, D-134).
  await page.getByRole('button', { name: `Choose the network address of abc-sw-${tag} from its file` }).click();
  const chooser = page.getByRole('dialog');
  await expect(chooser.getByText('suggested', { exact: true })).toBeVisible();
  await chooser.getByRole('button', { name: 'Use 198.51.100.11' }).click();
  await expect(chooser).toBeHidden();

  const table = page.getByRole('table', { name: 'Devices of this system in the network' });
  const row = table.getByRole('row', { name: new RegExp(`abc-sw-${tag}`) });
  await expect(row.getByText('198.51.100.11').first()).toBeVisible();
  await expect(row.getByText('192.168.1.1').first()).toBeVisible();  // the bench address is kept

  // Check all from this PC: each address of each device, network then bench.
  await page.getByRole('button', { name: 'Check all from this PC' }).click();
  await expect(table.getByRole('columnheader', { name: 'Check from this PC' })).toBeVisible();
  await expect(row.getByText('Network', { exact: true })).toBeVisible();
  await expect(row.getByText('Bench', { exact: true })).toBeVisible();
  // Check all from the BFW (D-128): the simulated FortiGate pings the others in one session.
  await page.getByRole('button', { name: 'Check all from the BFW' }).click();
  await expect(table.getByRole('columnheader', { name: 'Check from the BFW' })).toBeVisible();

  // UNDM's own test reaches the simulated unit at its network address first; the bench address stays.
  const test1 = await json(await request.post(`/api/devices/${sw.id}/operations/check_reachability`));
  expect(test1.status).toBe('success');
  expect(test1.via).toBe('network');
  const device = await json(await request.get(`/api/devices/${sw.id}`));
  expect(device.connection.paths.map((p: { via: string; address: string }) => `${p.via} ${p.address}`))
    .toEqual(['network 198.51.100.11', 'bench 192.168.1.1']);
  // Plans are made as well (D-135): either address.
  const plan = await request.post(`/api/devices/${sw.id}/restart-plan`);
  expect(plan.status()).toBe(201);

  // Troubleshoot (D-128): a simulated target starts no program.
  await page.goto(`/devices/${sw.id}?tab=troubleshoot`);
  await expect(page.getByLabel('To', { exact: true })).toHaveValue('198.51.100.11');
  await page.getByRole('button', { name: 'Ping', exact: true }).click();
  await expect(page.getByText('Simulated: nothing was sent.')).toBeVisible();
  await page.getByRole('button', { name: 'Traceroute', exact: true }).click();
  // Through the BFW to the network address.
  const hops = page.getByRole('table', { name: 'Hops to 198.51.100.11' });
  await expect(hops.getByRole('link', { name: `abc-fw-${tag}` })).toBeVisible();
  await expect(hops.getByRole('link', { name: `abc-sw-${tag}` })).toBeVisible();
});

/** Where it runs (D-146): a plan on a device with a network address can be run at its bench address
 *  only; the plan page says where UNDM reached it. Simulated devices; RFC 5737 addresses. */
test('a plan runs at the bench address when chosen, and the plan page says so', async ({ page, request }) => {
  const tag = Math.random().toString(36).slice(2, 8);
  const json = async (r: Awaited<ReturnType<typeof request.post>>) => {
    if (!r.ok()) throw new Error(`${r.url()} → ${r.status()} ${await r.text()}`);
    return r.json();
  };
  const project = await json(await request.post('/api/projects', { data: { name: `Practice B010 ${tag}` } }));
  const bb = await json(await request.post(`/api/projects/${project.id}/devices`, { data: { environment: 'simulated',
    name: `abc-bb-${tag}`, manufacturer: 'Black Box', model: 'LIG1014A', category: 'switch', driver_id: 'mock.blackbox.switch',
    role: 'Black Box LIG1014A', management_address: '192.0.2.21' } }));
  await json(await request.post(`/api/devices/${bb.id}/configs/import`, { data: { filename: `tetra_${tag}.txt`,
    text: `hostname abc-bb-${tag}\nvlan 1001\n!\ninterface vlan 1\n ip address 192.0.2.21 255.255.255.0\n!\nend\n` } }));
  await json(await request.put(`/api/devices/${bb.id}/network-address`, { data: { address: '198.51.100.21' } }));

  await page.goto(`/devices/${bb.id}/reload`);
  const where = page.getByRole('radiogroup', { name: 'Where it runs' });
  await expect(where.getByRole('radio', { name: /Network address first/ })).toBeChecked();
  await where.getByRole('radio', { name: /Bench address only/ }).check();
  await page.getByRole('button', { name: 'Make the plan' }).click();
  await expect(page.getByText('at its bench address 192.0.2.21 (chosen: bench address only)')).toBeVisible({ timeout: 30_000 });
});

/** Why a file request may not arrive (D-147): the device's Troubleshoot tab reads this PC's firewall and
 *  the BFW's files. A simulated device: this PC is not checked; without a BFW chosen, that is said. */
test('the way of a file request is checked from the Troubleshoot tab', async ({ page, request }) => {
  const tag = Math.random().toString(36).slice(2, 8);
  const json = async (r: Awaited<ReturnType<typeof request.post>>) => {
    if (!r.ok()) throw new Error(`${r.url()} → ${r.status()} ${await r.text()}`);
    return r.json();
  };
  const project = await json(await request.post('/api/projects', { data: { name: `Practice B011 ${tag}` } }));
  const sw = await json(await request.post(`/api/projects/${project.id}/devices`, { data: { environment: 'simulated',
    name: `abc-sw-${tag}`, manufacturer: 'Aruba', model: '2930F', category: 'switch', driver_id: 'mock.aruba.aos_switch',
    management_address: '192.0.2.31' } }));
  await json(await request.put(`/api/devices/${sw.id}/network-address`, { data: { address: '198.51.100.31' } }));

  await page.goto(`/devices/${sw.id}?tab=troubleshoot`);
  await expect(page.getByRole('heading', { name: 'File transfers to this device' })).toBeVisible();
  await page.getByRole('button', { name: 'Check the way for file transfers' }).click();
  await expect(page.getByText('This PC: Not checked.')).toBeVisible();
  await expect(page.getByText("The BFW's files: Cannot tell.")).toBeVisible();
  await expect(page.getByText(/Choose the system's BFW first/)).toBeVisible();
});
