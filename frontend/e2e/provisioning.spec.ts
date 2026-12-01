import { expect, test } from '@playwright/test';

/** Console setup of a simulated ArubaOS-Switch, opened from its device menu (in Stage a system, D-141). */
test('console bootstrap on the simulated console: run, verify, re-run is a no-op', async ({ page }) => {
  const id = String(Date.now()).slice(-6);
  const name = `dmz-sw-${id}`;
  await page.goto('/systems');
  await page.getByRole('button', { name: 'New system' }).click();
  await page.getByLabel('System name').fill(`Bootstrap ${id}`);
  await page.getByRole('button', { name: 'Create system' }).click();

  await page.getByRole('button', { name: 'Add device' }).first().click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('combobox', { name: 'Device model' }).click();
  await page.getByRole('option', { name: /Aruba 2930F/ }).click();
  await dialog.getByText('Simulated device', { exact: true }).click();  // D-141: a new system adds real devices unless told
  await dialog.getByLabel('Device name').fill(name);
  await dialog.getByRole('button', { name: 'Add device' }).click();
  await expect(dialog).toBeHidden();

  await page.getByRole('link', { name }).click();
  // D-122: console setup is in the device's menu (⋯), with the rest of what can be done to it.
  await page.getByRole('button', { name: `Actions for ${name}` }).click();
  await page.getByRole('menuitem', { name: 'Console setup' }).click();
  // D-141: a model Stage a system stages has its console setup there (one way for each task).
  await expect(page.getByRole('heading', { name: `${name}: console` })).toBeVisible();

  await page.getByLabel('Untagged port').fill('2');
  await page.getByLabel('Address / prefix').fill('192.168.1.2/24');
  await page.getByRole('button', { name: 'Preview commands' }).click();
  await expect(page.getByText('ip address 192.168.1.2 255.255.255.0')).toBeVisible();
  await expect(page.getByText('write memory', { exact: false }).first()).toBeVisible();

  const runBootstrap = async () => {
    await page.getByRole('button', { name: 'Run console setup…' }).click();
    const modal = page.getByRole('dialog');
    await expect(modal.getByRole('button', { name: 'Run console setup' })).toBeDisabled();
    await modal.getByLabel(/Type the device name to confirm/).fill(name);
    await modal.getByRole('button', { name: 'Run console setup' }).click();
    await expect(modal).toBeHidden();
  };

  await runBootstrap();
  await expect(page.getByText('Console setup done').first()).toBeVisible();
  await expect(page.getByText('read back and verified')).toBeVisible();
  await expect(page.getByText('saved (write memory)')).toBeVisible();
  await expect(page.getByText('<<< untagged 2')).toBeVisible();

  await runBootstrap();
  await expect(page.getByText('Already set up — nothing was changed')).toBeVisible();

  await page.getByRole('button', { name: 'Back to Bench check' }).first().click();
  await expect(page.getByRole('heading', { name: 'Does each device answer?' })).toBeVisible();
});
