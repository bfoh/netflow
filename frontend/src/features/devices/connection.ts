import type { Device, DeviceConnection, DevicePath } from '../../types/api';

/**
 * How UNDM reaches the device (D-125, D-135): at its network address or its bench address, the
 * first that answers. This is the one that answered last, else the first it tries; nothing is sent
 * to show it. Older answers without `connection` mean the bench.
 */
export function connectionOf(device: Device): DeviceConnection {
  return device.connection ?? {
    via: 'bench', address: device.management_address, port: device.management_port,
    driver_id: device.driver_id, capabilities: device.capabilities, problem: null,
  };
}

/** Every way UNDM has to the device, in the order it tries them: network, then bench (D-135). */
export function waysOf(device: Device): DevicePath[] {
  const conn = connectionOf(device);
  return conn.paths ?? [{ via: conn.via, address: conn.address, port: conn.port, driver_id: conn.driver_id,
    console: false, problem: conn.problem, capabilities: conn.capabilities }];
}
