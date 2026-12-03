import type {
  AuditEvent, CheckAllRow, DeviceServices, FilledAddress, NetconfHelloReading, ServicesReading, PingAnswer, TraceAnswer, FileAddresses, ReachedVia, BootstrapPreview, BootstrapProfile, BootstrapResult, ConsoleProgress, PciMapping, Compatibility, ConfigDiff, ConfigVersion, CredentialRef, CertificateSubject, Guided, SharedLoginGroup, SharedLoginsResult, ComparedFile, ConfigTemplate, GeneratedFile, LoginDefaults, TemplateFile, TemplateRole, Deployment, DeploymentSummary, Device, DeviceInput, DeviceIntent, DeviceModel, Driver, FirmwareImage, GenerateResult, OperationResult, Policy, Project, SafetySwitch, SerialPort, StagingIndex, StagingPlan, StagingStepInput, Topology, TopologyLink, TopologyLinkInput, TransferCheck, Via,
} from '../types/api';

const ACTOR_KEY = 'undm.actor';

/** Name used to attribute actions. Attribution only: the API has no authentication yet. */
export function getActor(): string {
  try {
    return localStorage.getItem(ACTOR_KEY) || 'local-user';
  } catch {
    return 'local-user';
  }
}

export function setActor(name: string): void {
  try {
    localStorage.setItem(ACTOR_KEY, name);
  } catch {
    /* storage unavailable: fall back to default */
  }
}

export class ApiError extends Error {
  readonly status: number;
  readonly details?: unknown;

  constructor(status: number, message: string, details?: unknown) {
    super(message);
    this.status = status;
    this.details = details;
  }
}

function describe(body: unknown, status: number): string {
  if (body && typeof body === 'object') {
    const b = body as { error?: string; detail?: unknown };
    if (b.error) return b.error;
    if (Array.isArray(b.detail)) {
      return b.detail
        .map((d: { loc?: unknown[]; msg?: string }) =>
          `${(d.loc ?? []).slice(1).join('.')}: ${d.msg ?? 'invalid'}`)
        .join('; ');
    }
    if (typeof b.detail === 'string') return b.detail;
  }
  if (status >= 500) return `UNDM could not answer (error ${status}). Is UNDM still running? Its window or log says why.`;
  return `Request failed (${status})`;
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const isForm = body instanceof FormData;
  const res = await fetch(`/api${path}`, {
    method,
    headers: isForm ? { 'X-UNDM-Actor': getActor() }
      : { 'Content-Type': 'application/json', 'X-UNDM-Actor': getActor() },
    body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
  });
  if (res.status === 204) return undefined as T;
  const data: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    const details = data && typeof data === 'object' ? (data as { details?: unknown }).details : undefined;
    throw new ApiError(res.status, describe(data, res.status), details);
  }
  return data as T;
}

/** Download a zip of files; returns its name and what the backend left out (and why). */
async function downloadZip(method: 'GET' | 'POST', path: string, fallbackName: string, body?: unknown): Promise<{ name: string; skipped: string[] }> {
  const res = await fetch(`/api${path}`, {
    method, headers: { 'X-UNDM-Actor': getActor(), ...(body ? { 'Content-Type': 'application/json' } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  if (!res.ok) {
    const data: unknown = await res.json().catch(() => null);
    throw new ApiError(res.status, describe(data, res.status));
  }
  const name = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') ?? '')?.[1] ?? fallbackName;
  let skipped: string[] = [];
  try {
    skipped = JSON.parse(decodeURIComponent(res.headers.get('X-UNDM-Skipped') ?? '%5B%5D')) as string[];
  } catch {
    skipped = [];
  }
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement('a'), { href: url, download: name });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
  return { name, skipped };
}

/** Download a file the backend makes (e.g. a system package) under the name it gives. */
async function download(path: string, fallbackName: string): Promise<string> {
  const res = await fetch(`/api${path}`, { headers: { 'X-UNDM-Actor': getActor() } });
  if (!res.ok) {
    const data: unknown = await res.json().catch(() => null);
    throw new ApiError(res.status, describe(data, res.status));
  }
  const name = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') ?? '')?.[1] ?? fallbackName;
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement('a'), { href: url, download: name });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
  return name;
}

export interface Reachability {
  device_id: string; address: string; state: 'answers' | 'no_answer' | 'simulated' | 'no_address';
  /** Where it answered (or was last tried): its network or its bench address (D-135). */
  via?: ReachedVia;
}
export interface DeviceLogEntry {
  time: string; source: 'audit' | 'plan'; kind: string; status: string; message: string; actor: string; plan_id: string | null;
}

export interface SystemImport {
  project: Project;
  summary: { devices: number; files: number; logins: string[]; links: number; firmware_added: number;
    firmware_already_here: number; exported_by?: string; exported_at?: string };
}

export const api = {
  benchLog: async (pid: string, hours: number) => {
    const res = await fetch(`/api/projects/${pid}/bench-log?hours=${hours}`, { headers: { 'X-UNDM-Actor': getActor() } });
    if (!res.ok) {
      const data: unknown = await res.json().catch(() => null);
      throw new ApiError(res.status, describe(data, res.status));
    }
    return res.text();
  },
  exportSystem: (pid: string, includeFirmware: boolean) =>
    download(`/projects/${pid}/export?include_firmware=${includeFirmware}`, 'system.undm'),
  downloadBackups: (pid: string) => download(`/projects/${pid}/backups.zip`, 'backups.zip'),
  importSystem: (file: File, name?: string) => {
    const form = new FormData();
    form.append('file', file);
    if (name?.trim()) form.append('name', name.trim());
    return request<SystemImport>('POST', '/systems/import', form);
  },
  health: () => request<{ status: string; version: string; problem?: string | null }>('GET', '/health'),
  drivers: () => request<Driver[]>('GET', '/drivers'),
  policy: () => request<Policy>('GET', '/policy'),
  changePolicy: (changes: Partial<Record<SafetySwitch, boolean>>) => request<Policy>('PUT', '/policy', changes),
  finishStaging: (pid: string, deviceIds: string[]) => request<Project>('POST', `/projects/${pid}/finish`, { device_ids: deviceIds }),
  reopenStaging: (pid: string) => request<Project>('POST', `/projects/${pid}/reopen`),
  // Team templates and generated files (D-111).
  templates: () => request<ConfigTemplate[]>('GET', '/templates'),
  importTemplate: (body: TemplateFile & { role: TemplateRole; verify?: TemplateFile }) =>
    request<{ template: ConfigTemplate; to_check: string[]; verified_bytes: boolean | null; accepted: string[] }>('POST', '/templates', body),
  /** Every template for a zone (and system), byte for byte as the team writes the files (one zip). */
  downloadTemplateFiles: (zone: number, system?: string | null) =>
    downloadZip('GET', `/templates/files.zip?zone=${zone}${system ? `&system=${encodeURIComponent(system)}` : ''}`,
      `z${String(zone).padStart(3, '0')}-files.zip`),
  downloadTemplateFile: (role: TemplateRole, zone: number | null, system?: string | null) =>
    download(`/templates/${role}/file?${zone ? `zone=${zone}` : ''}${system ? `&system=${encodeURIComponent(system)}` : ''}`, `${role}.txt`),
  /** A system's files for its zone and system (the modem's password from its login, D-114). */
  downloadSystemFiles: (pid: string, assignments: Partial<Record<TemplateRole, string>>) =>
    downloadZip('POST', `/projects/${pid}/files.zip`, 'files.zip', { assignments }),
  pciMapping: () => request<PciMapping | null>('GET', '/settings/pci-mapping'),
  importPciMapping: (file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<PciMapping>('POST', '/settings/pci-mapping', form);
  },
  pciRow: (system: string) => request<{ system: string; pcis: (number | null)[] }>('GET', `/settings/pci-mapping/${encodeURIComponent(system)}`),
  deleteTemplate: (id: string) => request<void>('DELETE', `/templates/${id}`),
  previewTemplate: (role: TemplateRole, zone: number) =>
    request<{ filename: string; text: string }>('GET', `/templates/${role}/preview?zone=${zone}`),
  compareFiles: (pid: string, assignments: Partial<Record<TemplateRole, string>>) =>
    request<ComparedFile[]>('POST', `/projects/${pid}/compare-files`, { assignments }),
  generateFiles: (pid: string, assignments: Partial<Record<TemplateRole, string>>) =>
    request<GeneratedFile[]>('POST', `/projects/${pid}/generate-files`, { assignments }),
  credentialRefs: (pid: string) => request<CredentialRef[]>('GET', `/projects/${pid}/credential-refs`),
  createCredentialRef: (pid: string, body: { name: string; provider?: string; locator?: string }) =>
    request<CredentialRef>('POST', `/projects/${pid}/credential-refs`, body),
  setCredentialSecret: (refId: string, username: string, password: string) =>
    request<CredentialRef>('PUT', `/credential-refs/${refId}/secret`, { username, password }),
  deleteCredentialRef: (refId: string) => request<void>('DELETE', `/credential-refs/${refId}`),
  // For all systems (D-105).
  sharedLogins: () => request<CredentialRef[]>('GET', '/credential-refs'),
  loginsFromSystems: () => request<SharedLoginGroup[]>('GET', '/credential-refs/from-systems'),
  shareLogins: (names: Record<string, string>) =>
    request<SharedLoginsResult>('POST', '/credential-refs/from-systems', { names }),
  createSharedLogin: (body: { name: string; provider?: string; locator?: string }) =>
    request<CredentialRef>('POST', '/credential-refs', body),
  loginDefaults: () => request<LoginDefaults>('GET', '/settings/defaults'),
  setLoginDefaults: (body: LoginDefaults) => request<LoginDefaults>('PUT', '/settings/defaults', body),
  sharedCertificate: () => request<{ subject: CertificateSubject | null }>('GET', '/settings/certificate'),
  setSharedCertificate: (subject: CertificateSubject | null) =>
    request<{ subject: CertificateSubject | null }>('PUT', '/settings/certificate', { subject }),
  deviceModels: () => request<DeviceModel[]>('GET', '/device-models'),

  projects: () => request<Project[]>('GET', '/projects'),
  project: (id: string) => request<Project>('GET', `/projects/${id}`),
  createProject: (body: Partial<Project>) => request<Project>('POST', '/projects', body),
  updateProject: (id: string, body: Partial<Project>) =>
    request<Project>('PATCH', `/projects/${id}`, body),
  deleteProject: (id: string) => request<void>('DELETE', `/projects/${id}`),

  allDevices: () => request<Device[]>('GET', '/devices'),
  projectDevices: (pid: string) => request<Device[]>('GET', `/projects/${pid}/devices`),
  device: (id: string) => request<Device>('GET', `/devices/${id}`),
  createDevice: (pid: string, body: DeviceInput) =>
    request<Device>('POST', `/projects/${pid}/devices`, body),
  updateDevice: (id: string, body: DeviceInput) => request<Device>('PATCH', `/devices/${id}`, body),
  openSsh: (id: string) => request<{ command: string; address?: string }>('POST', `/devices/${id}/open-ssh`),
  deviceServices: (id: string) => request<DeviceServices>('GET', `/devices/${id}/services`),
  discoverServices: (id: string) => request<ServicesReading>('POST', `/devices/${id}/services/discover`),
  netconfHello: (id: string, credentialRefId: string) =>
    request<NetconfHelloReading>('POST', `/devices/${id}/services/netconf-hello`, { credential_ref_id: credentialRefId }),
  guided: (id: string) => request<Guided>('GET', `/devices/${id}/guided`),
  guidedDone: (id: string, step: string, body: { note?: string; version_id?: string | null; image_id?: string | null }) =>
    request<Guided>('POST', `/devices/${id}/guided/${step}`, body),
  guidedUndo: (id: string, step: string) => request<Guided>('DELETE', `/devices/${id}/guided/${step}`),
  guidedFileUrl: (id: string, versionId: string) => `/api/devices/${id}/guided-file/${versionId}`,
  firmwareFileUrl: (imageId: string) => `/api/firmware/images/${imageId}/file`,
  openConsole: (id: string, body?: { console_port?: string | null; console_speed?: number | null }) =>
    request<{ program: string; console_port: string; console_speed: number; command: string }>('POST', `/devices/${id}/open-console`, body),
  consoleSettings: (id: string) => request<{ console_port: string | null; console_speed: number | null; source: string; speeds: number[] }>(
    'GET', `/devices/${id}/console-settings`),
  restartPlan: (id: string) => request<Deployment>('POST', `/devices/${id}/restart-plan`),
  uploadLicense: (id: string, file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<{ id: string; filename: string; sha256: string }>('POST', `/devices/${id}/license`, form);
  },
  /** Forget the web certificate kept for a device's uploads through its web page (D-150). */
  forgetWebCertificate: (id: string) =>
    request<{ device_id: string; status: string }>('POST', `/devices/${id}/web-certificate/forget`),
  licensePlan: (id: string, versionId: string, via?: Via | null) =>
    request<Deployment>('POST', `/devices/${id}/license-plan`, { version_id: versionId, ...(via ? { via } : {}) }),
  reachability: (pid: string) => request<Reachability[]>('GET', `/projects/${pid}/reachability`),
  ping: (pid: string, body: { source: string; target: string; count?: number }) =>
    request<PingAnswer>('POST', `/projects/${pid}/troubleshoot/ping`, body),
  traceroute: (pid: string, body: { source: string; target: string }) =>
    request<TraceAnswer>('POST', `/projects/${pid}/troubleshoot/traceroute`, body),
  checkAll: (pid: string, source = 'pc') => request<CheckAllRow[]>('POST', `/projects/${pid}/troubleshoot/check-all`, { source }),
  /** This PC's firewall and the BFW's files for a file the device fetches (D-147); read only. */
  transferCheck: (pid: string, deviceId: string) =>
    request<TransferCheck>('POST', `/projects/${pid}/troubleshoot/transfer-check`, { device_id: deviceId }),
  fileAddresses: (id: string) => request<FileAddresses>('GET', `/devices/${id}/file-addresses`),
  fillNetworkAddresses: (pid: string) => request<FilledAddress[]>('POST', `/projects/${pid}/network-addresses/fill`),
  setNetworkAddress: (id: string, body: { address: string | null; file?: string | null; line?: number | null }) =>
    request<Device>('PUT', `/devices/${id}/network-address`, body),
  setNetworkGateway: (pid: string, deviceId: string) =>
    request<Project>('PUT', `/projects/${pid}/network-gateway`, { device_id: deviceId }),
  deviceLog: (id: string, masked = false) => request<DeviceLogEntry[]>('GET', `/devices/${id}/log${masked ? '?masked=true' : ''}`),
  clearPortOff: (id: string) => request<Device>('POST', `/devices/${id}/port-off/clear`),
  deleteDevice: (id: string) => request<void>('DELETE', `/devices/${id}`),
  setIntent: (id: string, intent: DeviceIntent) =>
    request<Device>('PUT', `/devices/${id}/intent`, intent),
  generateConfig: (id: string) => request<GenerateResult>('POST', `/devices/${id}/configs/generate`),
  importConfig: (id: string, filename: string, text: string) =>
    request<ConfigVersion>('POST', `/devices/${id}/configs/import`, { filename, text }),
  configs: (id: string) => request<ConfigVersion[]>('GET', `/devices/${id}/configs`),
  config: (versionId: string) => request<ConfigVersion>('GET', `/configs/${versionId}`),
  configDiff: (fromVersion: string, toVersion: string) =>
    request<ConfigDiff>('GET', `/configs/diff?from_version=${fromVersion}&to_version=${toVersion}`),
  diagnostics: (id: string) => request<{ text: string }>('GET', `/devices/${id}/diagnostics`),
  runOperation: (id: string, op: string) =>
    request<OperationResult>('POST', `/devices/${id}/operations/${op}`),

  allDeployments: (limit = 50) => request<DeploymentSummary[]>('GET', `/deployments?limit=${limit}`),
  deployments: (pid: string) => request<DeploymentSummary[]>('GET', `/projects/${pid}/deployments`),
  deployment: (id: string) => request<Deployment>('GET', `/deployments/${id}`),
  createDeployment: (pid: string, body: {
    device_ids: string[]; dry_run: boolean; apply_mode: string; config_versions?: Record<string, string>;
    secrets?: Record<string, Record<string, string>>; credentials_after?: Record<string, string>;
    via?: Via | null;
  }) =>
    request<Deployment>('POST', `/projects/${pid}/deployments`, body),
  approveDeployment: (id: string, window?: { window_start: string; window_end: string }) =>
    request<Deployment>('POST', `/deployments/${id}/approve`, window),
  firmwareImages: () => request<FirmwareImage[]>('GET', '/firmware/images'),
  uploadFirmware: (form: FormData) => request<FirmwareImage>('POST', '/firmware/images', form),
  approveFirmware: (id: string, unverifiedReason?: string) => request<FirmwareImage>('POST', `/firmware/images/${id}/approve`,
    unverifiedReason ? { unverified_reason: unverifiedReason } : undefined),
  /** Verify an uploaded image against the vendor's SHA-256 or SHA-512. */
  addFirmwareChecksum: (id: string, checksum: string) =>
    request<FirmwareImage>('POST', `/firmware/images/${id}/checksum`, { checksum }),
  retireFirmware: (id: string) => request<FirmwareImage>('POST', `/firmware/images/${id}/retire`),
  deleteFirmware: (id: string) => request<void>('DELETE', `/firmware/images/${id}`),
  firmwareCompatibility: (id: string, deviceIds: string[]) =>
    request<Compatibility[]>('POST', `/firmware/images/${id}/compatibility`, { device_ids: deviceIds }),
  createFirmwareDeployment: (pid: string, body: { device_ids: string[]; image_id: string; dry_run: boolean; allow_downgrade?: boolean; also_secondary?: boolean; via?: Via | null }) =>
    request<Deployment>('POST', `/projects/${pid}/firmware-upgrades`, body),
  /** Starts the run on the server and returns at once; the page follows its events. */
  executeDeployment: (id: string) => request<Deployment>('POST', `/deployments/${id}/execute?background=true`),
  /** Stops a running deployment at its next safe point. */
  stopDeployment: (id: string) => request<Deployment>('POST', `/deployments/${id}/stop`),
  createStaging: (pid: string, body: {
    device_id: string; base_version_id: string; site_version_id: string;
    credential_after_ref_id?: string | null; secrets?: Record<string, string>; first_login?: boolean;
    /** False: a new configuration on a staged unit leaves a finished system finished (D-144). */
    reopen_system?: boolean;
    via?: Via | null;
  }) => request<StagingPlan>('POST', `/projects/${pid}/staging-plans`, body),
  staging: (id: string) => request<StagingPlan>('GET', `/staging-plans/${id}`),
  createFirstLogin: (pid: string, deviceId: string) =>
    request<Deployment>('POST', `/projects/${pid}/first-login`, { device_id: deviceId }),
  approveStaging: (id: string, window?: { window_start: string; window_end: string }) =>
    request<StagingPlan>('POST', `/staging-plans/${id}/approve`, window),
  createDeviceStaging: (pid: string, body: { device_id: string; steps: StagingStepInput[] }) =>
    request<StagingPlan>('POST', `/projects/${pid}/device-staging`, body),
  projectStagings: (pid: string) => request<StagingIndex[]>('GET', `/projects/${pid}/staging-plans`),
  executeStaging: (id: string) => request<StagingPlan>('POST', `/staging-plans/${id}/execute?background=true`),
  stopStaging: (id: string) => request<StagingPlan>('POST', `/staging-plans/${id}/stop`),
  cancelDeployment: (id: string) => request<Deployment>('POST', `/deployments/${id}/cancel`),
  deleteDeployment: (id: string) => request<void>('DELETE', `/deployments/${id}`),
  markChecked: (id: string, note: string) => request<Deployment>('POST', `/deployments/${id}/checked`, { note }),

  serialPorts: () => request<SerialPort[]>('GET', '/provisioning/serial-ports'),
  bootstrapPreview: (id: string, profile: BootstrapProfile) =>
    request<BootstrapPreview>('POST', `/devices/${id}/provisioning/console-bootstrap/preview`, { profile }),
  consoleProgress: (id: string) => request<ConsoleProgress>('GET', `/devices/${id}/provisioning/console-progress`),
  /** The modem's first access (D-112): no settings to send. */
  firstAccessPreview: (id: string) =>
    request<BootstrapPreview>('POST', `/devices/${id}/provisioning/console-bootstrap/preview`, {}),
  consoleIdentify: (id: string, body: { serial_port: string; baudrate: number; current_credential_ref_id?: string | null }) =>
    request<{ state: 'configured' | 'factory_default' | 'new' | 'unknown'; hostname: string; message: string }>(
      'POST', `/devices/${id}/provisioning/console-identify`, body),
  consoleBootstrap: (id: string, body: {
    serial_port: string; baudrate: number; profile?: BootstrapProfile; confirm_device_name: string; allow_configured: boolean;
    erase_existing?: boolean; current_credential_ref_id?: string | null; confirm_hostname?: string;
  }) => request<BootstrapResult>('POST', `/devices/${id}/provisioning/console-bootstrap`, body),
  topology: (pid: string) => request<Topology>('GET', `/projects/${pid}/topology`),
  createLink: (pid: string, body: TopologyLinkInput) => request<TopologyLink>('POST', `/projects/${pid}/topology/links`, body),
  updateLink: (id: string, body: TopologyLinkInput) => request<TopologyLink>('PUT', `/topology/links/${id}`, body),
  deleteLink: (id: string) => request<void>('DELETE', `/topology/links/${id}`),
  savePositions: (pid: string, positions: Record<string, { x: number; y: number }>) =>
    request<Topology>('PUT', `/projects/${pid}/topology/positions`, positions),
  audit: (params: { limit?: number; target_id?: string } = {}) => {
    const q = new URLSearchParams();
    if (params.limit) q.set('limit', String(params.limit));
    if (params.target_id) q.set('target_id', params.target_id);
    const qs = q.toString();
    return request<AuditEvent[]>('GET', `/audit${qs ? `?${qs}` : ''}`);
  },
};

/** The message after an SSH window opened (D-136): its window stays open with ssh's last message when the session ends. */
export function sshOpened(name: string, address?: string): string {
  return `SSH window opened for ${name}${address ? ` at ${address}` : ''}: type the password there. If the session ends, the window keeps its last message.`;
}
