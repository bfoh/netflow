import { describe, expect, it } from 'vitest';

import { EMPTY_CHOICE, planSteps } from '../src/features/stage/choices';
import { addressTakenBy, assignRoles, deviceInputFor, ROLES } from '../src/features/stage/roles';
import type { Device, DeviceModel, LoginDefaults } from '../src/types/api';

const role = (key: string) => ROLES.find((r) => r.key === key)!;

describe('stage a system: steps per device', () => {
  it('a new FortiGate: first login, firmware, base with its login, then site with the tunnel key', () => {
    const { steps, missing } = planSteps(role('firewall'), {
      ...EMPTY_CHOICE, imageId: 'img', baseId: 'b', siteId: 's', loginAfter: 'base-login', secrets: { slot: 'key' } });
    expect(missing).toEqual([]);
    expect(steps).toEqual([
      { kind: 'first_login' },
      { kind: 'firmware', image_id: 'img', allow_downgrade: false, also_secondary: false },
      { kind: 'configuration', version_id: 'b', credential_after_ref_id: 'base-login' },
      { kind: 'configuration', version_id: 's', secrets: { slot: 'key' } },
    ]);
  });

  it('firmware can be left as it is; a missing file is named', () => {
    const { steps, missing } = planSteps(role('blackbox'), { ...EMPTY_CHOICE });
    expect(steps).toEqual([]);
    expect(missing).toEqual(['the team file']);
  });

  it('each device plays one role; names decide between the two 2930F', () => {
    const d = (id: string, name: string, model: string) => ({ id, name, model } as Device);
    const roles = assignRoles([d('1', 'sys-sw-b', '2930F'), d('2', 'sys-sw-a', '2930F'), d('3', 'x', 'FortiGate-101F')]);
    expect(roles.aruba_a?.id).toBe('2');
    expect(roles.aruba_b?.id).toBe('1');
    expect(roles.firewall?.id).toBe('3');
    expect(roles.blackbox).toBeUndefined();
  });

  it('renamed devices at one address keep the role the wizard gave them', () => {
    const d = (id: string, name: string, r: string) => ({ id, name, model: '2930F', management_address: '192.168.1.1', role: r } as Device);
    const roles = assignRoles([d('1', 'site-lte-sw', 'Aruba 2930F (OOBM port 3)'), d('2', 'site-dmz-sw', 'Aruba 2930F (OOBM port 2)')]);
    expect(roles.aruba_a?.id).toBe('2');
    expect(roles.aruba_b?.id).toBe('1');
  });

  it("the team's name in the hostname decides over order and address (D-140)", () => {
    // Bench 2026-12-01: a BH-DMZ switch added second, at the first switch's address, was put in
    // the LTE switch's role and would have got the LTE switch's file.
    const d = (id: string, name: string, address: string) => ({ id, name, model: '2930F', management_address: address, role: '' } as Device);
    const roles = assignRoles([d('1', 'abc-bench-1', '192.168.1.1'), d('2', 'abc-BhDmz-1', '192.168.1.1')]);
    expect(roles.aruba_a?.id).toBe('2');
    expect(roles.aruba_b?.id).toBe('1');
    const lte = assignRoles([d('1', 'abc-Lte-1', '192.168.1.1'), d('2', 'abc-other', '192.168.1.2')]);
    expect(lte.aruba_b?.id).toBe('1');
    expect(lte.aruba_a?.id).toBe('2');
    // A role the wizard gave still wins over the name.
    const given = assignRoles([{ ...d('1', 'abc-BhDmz-1', ''), role: 'Aruba 2930F (OOBM port 3)' }, d('2', 'abc-x', '')]);
    expect(given.aruba_b?.id).toBe('1');
  });

  it('without names, the bench address decides which 2930F plays which role', () => {
    const d = (id: string, address: string) => ({ id, name: `sw${id}`, model: '2930F', management_address: address } as Device);
    const roles = assignRoles([d('1', '192.168.1.2'), d('2', '192.168.1.1')]);
    expect(roles.aruba_a?.id).toBe('2');
    expect(roles.aruba_b?.id).toBe('1');
  });
});

describe('making room for the second switch (D-107)', () => {
  const sw = (id: string, address: string, capabilities: string[], extra?: object) => ({ id, name: `sw-${id}`, model: '2930F',
    environment: 'lab', management_address: address, capabilities, observed_facts: extra ? { extra } : null } as unknown as Device);
  const b = sw('b', '192.168.1.2', []);

  it('the plan of the switch that moves gets a step that moves the other one aside first', () => {
    const a = sw('a', '192.168.1.1', ['supports_management_port_off']);
    const { steps } = planSteps(role('aruba_b'), { ...EMPTY_CHOICE, imageId: 'i', fileId: 'f' }, b, a);
    expect(steps.map((s) => s.kind)).toEqual(['firmware', 'free_address', 'configuration']);
    expect(steps[1]).toEqual({ kind: 'free_address', other_device_id: 'a' });
  });

  it('not when the other device cannot be moved by UNDM, or already was', () => {
    const plain = sw('a', '192.168.1.1', []);
    expect(planSteps(role('aruba_b'), { ...EMPTY_CHOICE, fileId: 'f' }, b, plain).steps.map((s) => s.kind)).toEqual(['configuration']);
    const moved = sw('a', '192.168.1.1', ['supports_management_port_off'], { management_port_off: { port: '2', since: '' } });
    expect(addressTakenBy(role('aruba_b'), b, [{ device: moved }, { device: b }])).toBeUndefined();
  });
});

describe('login after loading (D-092)', () => {
  const real = (model: string) => ({ id: 'x', model, environment: 'lab', capabilities: [] } as unknown as Device);
  const sim = (model: string) => ({ id: 'x', model, environment: 'simulated', capabilities: [] } as unknown as Device);

  it('a real Black Box needs it: its team file sets the approved password', () => {
    const c = { ...EMPTY_CHOICE, fileId: 'f' };
    expect(planSteps(role('blackbox'), c, real('LIG1014A')).missing).toEqual(['the login after loading (its team file sets the approved password)']);
    const ok = planSteps(role('blackbox'), { ...c, loginAfter: 'approved' }, real('LIG1014A'));
    expect(ok.missing).toEqual([]);
    expect(ok.steps).toEqual([{ kind: 'configuration', version_id: 'f', credential_after_ref_id: 'approved' }]);
  });

  it('not for a simulated Black Box, nor a 2930F (its console setup gave it the approved login)', () => {
    expect(planSteps(role('blackbox'), { ...EMPTY_CHOICE, fileId: 'f' }, sim('LIG1014A')).missing).toEqual([]);
    expect(planSteps(role('aruba_a'), { ...EMPTY_CHOICE, fileId: 'f' }, real('2930F')).missing).toEqual([]);
  });

  it('a 2930F that kept its previous password needs it (D-102)', () => {
    const kept = { id: 'x', model: '2930F', environment: 'lab', capabilities: [],
      observed_facts: { extra: { login_after_loading_needed: true } } } as unknown as Device;
    expect(planSteps(role('aruba_b'), { ...EMPTY_CHOICE, fileId: 'f' }, kept).missing)
      .toEqual(['the login after loading (the switch kept its previous password; its file sets the approved one)']);
  });

  it('a real FortiGate needs it for its base file', () => {
    const c = { ...EMPTY_CHOICE, firstLogin: false, baseId: 'b', siteId: 's' };
    expect(planSteps(role('firewall'), c, real('FortiGate-101F')).missing).toEqual(['the login after loading (its base file sets its own admin password)']);
  });
});

describe('two devices ending at one address (D-091)', () => {
  const sw = (id: string, address: string) => ({ device: { id, name: `sw-${id}`, model: '2930F', management_address: address } as Device });
  const b = ROLES.find((r) => r.key === 'aruba_b')!;
  const a = ROLES.find((r) => r.key === 'aruba_a')!;

  it('the switch on its temporary address waits for the one already at the final address', () => {
    const all = [sw('a', '192.168.1.1'), sw('b', '192.168.1.2')];
    expect(addressTakenBy(b, all[1].device, all)?.id).toBe('a');
    expect(addressTakenBy(a, all[0].device, all)).toBeUndefined();  // its file keeps its address
  });

  it('nothing to wait for once moved, or with one switch only', () => {
    const moved = [sw('a', '192.168.1.1'), sw('b', '192.168.1.1')];
    expect(addressTakenBy(b, moved[1].device, moved)).toBeUndefined();
    const alone = [sw('b', '192.168.1.2')];
    expect(addressTakenBy(b, alone[0].device, alone)).toBeUndefined();
  });
});

describe('device address check', () => {
  it('accepts addresses and host names, refuses the rest', async () => {
    const { addressProblem } = await import('../src/services/validation');
    for (const ok of ['', '192.0.2.1', 'switch-1.example.net', 'fe80::1']) expect(addressProblem(ok)).toBeNull();
    for (const bad of ['192.0.2.300', '192.0.2.1/24', '192.0.2.1:22', 'two words']) expect(addressProblem(bad)).not.toBeNull();
  });
});

describe('FortiGate license in the staging plan (D-109)', () => {
  const fg = { id: 'fw', model: 'FortiGate-101F', environment: 'lab',
    capabilities: ['supports_license_file', 'supports_first_login_setup'] } as unknown as Device;
  const c = { ...EMPTY_CHOICE, firstLogin: false, baseId: 'b', siteId: 's', loginAfter: 'l' };

  it('is the last step when the file is there, and absent otherwise (loaded later)', () => {
    expect(planSteps(role('firewall'), { ...c, licenseId: 'lic' }, fg).steps.map((s) => s.kind))
      .toEqual(['configuration', 'configuration', 'license']);
    expect(planSteps(role('firewall'), { ...c, licenseId: 'lic' }, fg).steps[2]).toEqual({ kind: 'license', version_id: 'lic' });
    const without = planSteps(role('firewall'), c, fg);
    expect(without.steps.map((s) => s.kind)).toEqual(['configuration', 'configuration']);
    expect(without.missing).toEqual([]);  // never required
  });
});

describe('stage a system: the device a role adds (D-121)', () => {
  const defaults: LoginDefaults = {
    firewall: { login: 'approved', login_after: 'base', tunnel_key: 'psk' }, blackbox: { login: 'factory', login_after: 'approved' },
    aruba: { login: 'approved', current: 'factory' }, modem: { login: 'modem-approved' },
  };
  const model = { model_id: 'fortinet-fg-101f', manufacturer: 'Fortinet', product_family: 'FortiGate', model: 'FortiGate-101F',
    category: 'firewall', os_family: 'FortiOS', drivers: [], support: '', notes: '' } as DeviceModel;

  it('a real device gets the bench address, its role and its default login', () => {
    expect(deviceInputFor(role('firewall'), { systemName: 'Practice B007z041', model, simulated: false, defaults })).toMatchObject({
      name: 'practice-b007z041-fw', manufacturer: 'Fortinet', model: 'FortiGate-101F', environment: 'lab',
      driver_id: role('firewall').realDriver, management_address: '192.168.1.99', role: 'FortiGate 101F', credential_ref_id: 'approved' });
  });

  it('a simulated device needs no login; the modem has its own default', () => {
    expect(deviceInputFor(role('firewall'), { systemName: 'x', model, simulated: true, defaults })).not.toHaveProperty('credential_ref_id');
    expect(deviceInputFor(role('modem'), { systemName: 'x', simulated: false, defaults })).toMatchObject({ credential_ref_id: 'modem-approved' });
    expect(deviceInputFor(role('modem'), { systemName: 'x', simulated: false, defaults })).not.toHaveProperty('management_address');
  });
});
