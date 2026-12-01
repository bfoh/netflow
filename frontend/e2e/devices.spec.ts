import { expect, test } from '@playwright/test';

/** The device menu on a simulated switch (D-099): right-click, Read information, Test, then its log.
 *  Fictional names, RFC 5737 address. */
test('device menu: check information, test, and the device log', async ({ page, request }) => {
  const id = String(Date.now()).slice(-6);
  const p = await (await request.post('/api/projects', { data: { name: `Menu ${id}`, purpose: 'Staging' } })).json();
  await request.post(`/api/projects/${p.id}/devices`, { data: {
    name: `menu-sw-${id}`, manufacturer: 'Aruba', model: '2930F', category: 'switch', os_family: 'ArubaOS-Switch',
    driver_id: 'mock.aruba.aos_switch', environment: 'simulated', management_address: '192.0.2.20' } });

  await page.goto(`/systems/${p.id}`);
  const row = page.getByRole('row', { name: new RegExp(`menu-sw-${id}`) });
  await row.click({ button: 'right' });
  await page.getByRole('menuitem', { name: 'Read information' }).click();
  const info = page.getByRole('dialog', { name: `Information · menu-sw-${id}` });
  await expect(info.getByText('Firmware', { exact: false }).first()).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(info).toBeHidden();

  await row.getByRole('button', { name: `Actions for menu-sw-${id}` }).click();
  await page.getByRole('menuitem', { name: 'Test connection' }).click();
  // D-145: the log is a tab of the device page (one click from its name), no longer a menu item.
  await row.getByRole('link', { name: `menu-sw-${id}` }).click();
  await page.getByRole('tab', { name: 'Log' }).click();
  await expect(page.getByRole('tab', { name: 'Log' })).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByText(/Test connection|Check reachability/i).first()).toBeVisible();
});

/** D-145: in a short window the menu of the last device fits it and scrolls inside itself, so its
 *  last item (Delete…) is reachable. Simulated devices; fictional names, RFC 5737 addresses. */
test('the device menu fits a short window and scrolls', async ({ page, request }) => {
  const id = String(Date.now()).slice(-6);
  const p = await (await request.post('/api/projects', { data: { name: `Short ${id}`, purpose: 'Staging' } })).json();
  for (let n = 1; n <= 5; n += 1) {
    await request.post(`/api/projects/${p.id}/devices`, { data: {
      name: `short-${id}-sw${n}`, manufacturer: 'Aruba', model: '2930F', category: 'switch', os_family: 'ArubaOS-Switch',
      driver_id: 'mock.aruba.aos_switch', environment: 'simulated', management_address: `192.0.2.${20 + n}` } });
  }
  await request.post(`/api/projects/${p.id}/devices`, { data: {
    name: `short-${id}-fw`, manufacturer: 'Fortinet', model: 'FortiGate-101F', category: 'firewall', os_family: 'FortiOS',
    driver_id: 'mock.fortinet.fortios', environment: 'simulated', management_address: '192.0.2.99' } });
  await page.setViewportSize({ width: 1280, height: 420 });
  await page.goto(`/systems/${p.id}`);
  const last = page.getByRole('button', { name: `Actions for short-${id}-fw` });
  await last.scrollIntoViewIfNeeded();
  await last.click();
  const menu = page.locator('[data-device-menu-dropdown]');
  await expect(menu).toBeVisible();
  const box = (await menu.boundingBox())!;
  expect(box.y).toBeGreaterThanOrEqual(0);
  expect(box.y + box.height).toBeLessThanOrEqual(420 + 1);
  const remove = menu.getByRole('menuitem', { name: 'Delete…' });
  await remove.scrollIntoViewIfNeeded();
  await expect(remove).toBeInViewport();
});
