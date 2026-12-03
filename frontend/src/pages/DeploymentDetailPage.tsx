import { Accordion, ActionIcon, Anchor, Button, Card, Code, CopyButton, Group, Menu, Modal, Stack, Stepper, Text, Textarea, Timeline, Title } from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import { useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { IconAlertTriangle, IconDots, IconTrash, IconX } from '@tabler/icons-react';
import { Link, useNavigate, useParams } from 'react-router';

import { EnvironmentBadge, StateBadge, Tag } from '../components/Badges';
import { DiffView } from '../components/DiffView';
import { PageHeader, QueryState } from '../components/Page';
import { useSystemCrumbs } from '../features/systems/crumbs';
import { Hint } from '../components/Hint';
import { Notice, type NoticeKind } from '../components/Notice';
import { SafetyHint } from '../components/SafetyHint';
import { fmtDate } from '../services/format';
import { RUNNING_STATES, useAction, useDeployment, usePolicy, useProjectDevices } from '../hooks/queries';
import { api, getActor } from '../services/api';
import { DecisionDialog } from '../features/plans/Decision';
import { DECISION_LABEL, type DecisionMode, decisionFor } from '../features/plans/soloApproval';
import { ReasonButton } from '../components/ReasonButton';
import type { Deployment, Device } from '../types/api';
import { whereItRan } from '../features/plans/where';
import { CheckLine } from '../features/troubleshoot/CommandToCopy';
import { applyModeLabel, PLAN_STAGES, planKind, stageLabel, stateLabel } from '../services/labels';
import { DialogError } from '../components/ConfirmDialog';
import { useConfirm } from '../hooks/useConfirm';
import { usePlanDelete } from '../hooks/usePlanDelete';
import { paths } from '../paths';
import { ROLES } from '../features/stage/roles';
import { LiveSiteHint } from '../features/plans/LiveSiteHint';

const STEPS: readonly string[] = PLAN_STAGES;
const STEP_OF: Record<string, number> = {
  draft: 0, validating: 0, awaiting_approval: 1, ready: 2, preflight: 2, backing_up: 3,
  deploying: 4, verifying: 5, recovering: 5, succeeded: 7, rolled_back: 7, recovery_required: 7,
  failed: 7, cancelled: 7,
};
// A dry run is not approved and goes from preflight straight to its end: no backup, change or verification.
const DRY_STEPS = ['Check and preview', 'Device check (read only)', 'Done'];
const DRY_STEP_OF: Record<string, number> = {
  draft: 0, validating: 0, ready: 1, preflight: 1, succeeded: 3, failed: 3, cancelled: 3,
};
const OUTCOME: Record<string, { kind: NoticeKind; title: string; text: string }> = {
  succeeded: { kind: 'success', title: 'Plan succeeded', text: 'Every changed device was verified against its intended configuration.' },
  failed: { kind: 'error', title: 'Plan failed before any change', text: 'No device was changed. The events below say why.' },
  rolled_back: { kind: 'caution', title: 'Plan failed and the device was put back', text: 'Every changed device was automatically restored from its backup.' },
  recovery_required: { kind: 'error', title: 'Needs attention', text: 'A device may be half-changed. Check each device below (for example on its console) before making further changes.' },
  cancelled: { kind: 'settled', title: 'Plan cancelled', text: 'No device was changed.' },
};

function Actions({ dep, onRunning }: { dep: Deployment; onRunning: (running: boolean) => void }) {
  const [decideOpen, { open: openDecide, close: closeDecide }] = useDisclosure();
  const firmware = dep.kind === 'firmware';
  const policy = usePolicy();
  const actor = getActor();
  // One rule on every page (D-141): approve and run in one confirmation, unless a second
  // person approves a firmware plan; the dialog is the staging plan's (D-121).
  const waits = dep.state === 'awaiting_approval';
  const choice = decisionFor(policy.data, { firmware: firmware && waits, maker: dep.created_by, actor });
  const [mode, setMode] = useState<DecisionMode>('run');
  const [ask, confirmDialog] = useConfirm();
  const [started, setStarted] = useState(false);
  const [stopOpen, { open: openStop, close: closeStop }] = useDisclosure();
  const stop = useAction(() => api.stopDeployment(dep.id), 'Stop requested');
  const cancel = useAction(() => api.cancelDeployment(dep.id), 'Plan cancelled', { errorInDialog: true });
  // Between the start request and the first stored step the plan still reads "ready".
  const running = started && dep.state === 'ready';
  const active = running || RUNNING_STATES.has(dep.state);
  useEffect(() => onRunning(running), [running, onRunning]);
  const canCancel = ['draft', 'awaiting_approval', 'ready'].includes(dep.state);
  const [askToDelete, deleteDialog, canDelete] = usePlanDelete();
  const navigate = useNavigate();
  const devices = useProjectDevices(dep.project_id);
  const planDevices = dep.targets.map((t) => devices.data?.find((x) => x.id === t.device_id))
    .filter((x) => !!x).map((x) => ({ name: x!.name, real: x!.environment !== 'simulated' }));
  const realNames = planDevices.filter((d) => d.real).map((d) => d.name);
  const targetDevices = dep.targets.map((t) => devices.data?.find((x) => x.id === t.device_id)).filter((x): x is Device => !!x);
  const decide = !dep.dry_run && ['awaiting_approval', 'ready'].includes(dep.state) && !active;
  const n = dep.targets.length;
  const what = (
    <Text size="sm">
      {firmware
        ? (dep.dry_run
          ? `Connects to ${n} device(s) and reads identity and running version. Nothing is changed.`
          : `Upgrades ${n} device(s) one at a time: back up configuration, stage, install, reboot, wait for the device, verify the version. Stops at the first failure.`)
        : dep.dry_run
          ? `Connects to ${n} device(s), checks identity and compares configurations. Nothing is changed.`
          : `Backs up and then changes ${n} device(s) with ${applyModeLabel(dep.apply_mode)}, verifies the result and puts the device back where it can if anything fails.`}
    </Text>
  );
  const press = (m: DecisionMode) => { setMode(m); openDecide(); };
  const title = mode === 'run' && dep.dry_run ? 'Run dry run' : DECISION_LABEL[mode];
  return (
    <Stack gap={4} align="flex-end">
    <Group align="flex-start">
      {waits && choice.mode === 'both' && <ReasonButton color="orange" disabled={!!choice.blocked} reason={choice.blocked}
        onClick={() => press('both')}>Approve and run…</ReasonButton>}
      {waits && choice.mode === 'approve' && <Button onClick={() => press('approve')}>Approve…</Button>}
      {dep.state === 'ready' && !started && <Button color={dep.dry_run ? 'indigo' : 'orange'} onClick={() => press('run')}>
        {dep.dry_run ? 'Run dry run…' : 'Run…'}</Button>}
      <DecisionDialog opened={decideOpen} onClose={closeDecide} title={title} mode={mode} what={what}
        devices={planDevices.length ? planDevices : [{ name: 'This device', real: false }]} readOnly={dep.dry_run}
        firmwareToApprove={firmware && waits} firmwareToRun={firmware} maker={dep.created_by}
        approve={(w) => api.approveDeployment(dep.id, firmware ? w : undefined)} run={() => api.executeDeployment(dep.id)}
        done={{ approve: 'Plan approved: it can run now', run: 'Run started on the server; the events below show each step' }}
        extra={<>{targetDevices.map((x) => <LiveSiteHint key={x.id} device={x} />)}</>}
        onDone={() => { if (mode !== 'approve') setStarted(true); }} />
      {confirmDialog}
      {deleteDialog}
      {!active && (canCancel || canDelete(dep)) && (
        <Menu position="bottom-end" withinPortal>
          <Menu.Target><ActionIcon variant="default" size="lg" aria-label="More actions"><IconDots size={18} /></ActionIcon></Menu.Target>
          <Menu.Dropdown>
            {canCancel && <Menu.Item onClick={() => ask({
              title: 'Cancel this plan?', confirmLabel: 'Cancel plan', cancelLabel: 'Keep it',
              message: 'The plan will not run and cannot be approved or run later. No device has been changed by it. Make a new plan if you need it again.',
              onConfirm: () => cancel.mutateAsync(),
            })}>Cancel plan…</Menu.Item>}
            {canDelete(dep) && <Menu.Item color="red" leftSection={<IconTrash size={14} />}
              onClick={() => askToDelete(dep, () => void navigate(paths.plans))}>Delete…</Menu.Item>}
          </Menu.Dropdown>
        </Menu>
      )}
      {active && <Button color="red" variant="light" onClick={openStop} loading={stop.isPending}
        disabled={stop.isSuccess}>{stop.isSuccess ? 'Stopping…' : 'Stop'}</Button>}
      <Modal opened={stopOpen} onClose={closeStop} title="Stop this plan?">
        <Stack>
          <Text size="sm">UNDM stops at the next safe point: between steps, while waiting for a device to come back, or
            while waiting for a device's answer. A command a device is already carrying out (a transfer, a restart) is not
            undone, and no rollback is started.</Text>
          <Text size="sm">If a device may already have been changed, the plan ends as <b>Needs attention</b> and names
            it: check that device before making further changes. If nothing was changed yet, it ends as <b>Failed</b>.</Text>
          <Group justify="flex-end">
            <Button variant="default" onClick={closeStop} data-autofocus>Cancel</Button>
            <Button color="red" onClick={() => { closeStop(); stop.mutate(); }}>Stop</Button>
          </Group>
        </Stack>
      </Modal>
    </Group>
    {decide && !decideOpen && <SafetyHint real={realNames.length > 0} firmware={firmware} />}
    </Stack>
  );
}

/** After a plan ends, where to go next (D-142): its staging plan (which leads back to Stage
 *  a system), the real upgrade after a dry run, or a new plan after one that did not complete. */
function nextStep(d: Deployment, devices: Map<string, Device>) {
  const button = (to: string, text: string) => <Button size="xs" variant="light" component={Link} to={to}>{text}</Button>;
  if (d.staging_id) return button(paths.staging(d.staging_id), 'Open the staging plan');
  if (d.kind === 'first_login' && d.state === 'succeeded') return button(paths.stage(d.project_id, 3), 'Next: Stage a system, Run');
  if (d.dry_run && d.kind === 'firmware' && d.state === 'succeeded') return button(paths.firmware(), 'Make the real upgrade plan');
  if (['failed', 'rolled_back', 'cancelled'].includes(d.state)) {
    // One team device (D-144): its new configuration the way its model takes it.
    const one = d.targets.length === 1 ? devices.get(d.targets[0].device_id) : undefined;
    if (one && ROLES.some((r) => r.model === one.model)) return button(paths.reload(one.id), 'Make a new plan');
    return button(paths.planNew({ system: d.project_id, devices: d.targets.map((t) => t.device_id).join(',') }), 'Make a new plan');
  }
  return undefined;
}

const SHOWN_EVENTS = 40;

/** A plan's events; long runs show the latest ones first, with the rest one click away. */
function EventList({ events, names }: { events: Deployment['events']; names: Map<string, { name: string }> }) {
  const [all, setAll] = useState(false);
  const hidden = all ? 0 : Math.max(0, events.length - SHOWN_EVENTS);
  const shown = events.slice(hidden);
  return (
    <Card withBorder>
      {hidden > 0 && <Button size="xs" variant="subtle" mb="sm" onClick={() => setAll(true)}>Show the {hidden} earlier events</Button>}
      <Timeline bulletSize={18} lineWidth={2} active={shown.length - 1}>
        {shown.map((e) => (
          <Timeline.Item key={e.seq} color={e.status === 'error' ? 'red' : e.status === 'warning' ? 'orange' : e.stage === 'lifecycle' ? 'indigo' : 'teal'}
            bullet={e.status === 'error' ? <IconX size={11} /> : e.status === 'warning' ? <IconAlertTriangle size={11} /> : undefined}
            title={<Text size="sm" fw={600}>{stageLabel(e.stage)}{e.device_id ? ` · ${names.get(e.device_id)?.name ?? ''}` : ''} — {stateLabel(e.status)}</Text>}>
            <Text size="sm" c="dimmed" style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{e.message}</Text>
            <Text size="xs" c="dimmed">{fmtDate(e.timestamp)}</Text>
          </Timeline.Item>
        ))}
      </Timeline>
    </Card>
  );
}

const RESTART_STEP = /^(waiting for the device to answer|loading the file: )/;
const fmtElapsed = (ms: number) => { const s = Math.max(0, Math.round(ms / 1000)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };
const zoned = (ts: string) => (/([zZ]|[+-]\d\d:?\d\d)$/.test(ts) ? ts : `${ts}Z`);

/** What is happening now, for how long, and whether a device is restarting (be patient). */
function Progress({ d, names }: { d: Deployment; names: Map<string, { name: string }> }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const id = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(id); }, []);
  const last = d.events[d.events.length - 1];
  const since = last ? now - new Date(zoned(last.timestamp)).getTime() : 0;
  const device = last?.device_id ? names.get(last.device_id)?.name ?? 'The device' : 'The device';
  const restarting = !!last && RESTART_STEP.test(last.message);
  return (
    <Stack gap="xs" mb="md">
      {restarting && (
        <Notice kind="caution" title={`${device} is restarting: please wait (${fmtElapsed(since)})`}
          details={<>A restart takes about 1–2 minutes (2930F on the bench: about 1 minute). UNDM checks every 20 seconds and
            continues by itself as soon as the device answers. If the device's management port changes with the new
            configuration, connect this PC there now (the latest event says where).</>}>
          Do not power it off or unplug it. UNDM continues by itself when it answers.
        </Notice>
      )}
      <Notice kind="status" title={`Running: ${RUNNING_STATES.has(d.state) ? stateLabel(d.state).toLowerCase() : 'starting'}…`}
        details={<>The run continues on the server even if you leave this page. Use <b>Stop</b> to end it at the next safe
          point.{d.kind === 'firmware' && !d.dry_run && ' A firmware upgrade takes several minutes per device: the image is transferred, written to flash, then the device restarts.'}</>}>
        {last ? <>Latest step ({fmtElapsed(since)} ago): {last.message}</> : 'Starting…'}
      </Notice>
    </Stack>
  );
}

/** The running configuration read back after the change: view it, or compare it with what was sent. */
function AfterConfig({ afterId, sentId }: { afterId: string; sentId: string | null }) {
  const [mode, setMode] = useState<'view' | 'compare' | null>(null);
  const after = useQuery({ queryKey: ['config', afterId], queryFn: () => api.config(afterId), enabled: mode !== null });
  const diff = useQuery({ queryKey: ['config-diff', sentId, afterId], queryFn: () => api.configDiff(sentId!, afterId),
    enabled: mode === 'compare' && !!sentId });
  return (
    <>
      <Group gap="xs">
        <Button size="xs" variant="light" onClick={() => setMode('view')}>View configuration after the plan</Button>
        {sentId && <Button size="xs" variant="default" onClick={() => setMode('compare')}>Compare with what was sent</Button>}
      </Group>
      <Modal opened={mode !== null} onClose={() => setMode(null)} size="xl"
        title={mode === 'compare' ? 'Sent (−) compared with the device afterwards (+)' : 'Configuration on the device afterwards'}>
        {mode === 'view' && (after.data
          ? <><Text size="xs" c="dimmed" mb="xs">Read back from the device by UNDM after the change ({after.data.reference}).</Text>
            <Code block style={{ maxHeight: '65vh', overflow: 'auto' }}>{after.data.text}</Code></>
          : <QueryState isLoading={after.isLoading} error={after.error} />)}
        {mode === 'compare' && (diff.data
          ? <><Text size="xs" c="dimmed" mb="xs">Lines only in what was sent are marked −; lines only on the device are marked +.
            A device often does not list settings that equal its defaults, and adds lines of its own.</Text>
            <div style={{ maxHeight: '65vh', overflow: 'auto' }}><DiffView diff={diff.data.unified} /></div></>
          : <QueryState isLoading={diff.isLoading} error={diff.error} />)}
      </Modal>
    </>
  );
}

/** A plan that needs attention: who checked it, or the later plan that did; else "Mark as checked…" (D-088). */
function AttentionPanel({ d }: { d: Deployment }) {
  const [opened, { open, close }] = useDisclosure();
  const [note, setNote] = useState('');
  const mark = useAction(() => api.markChecked(d.id, note), 'Marked as checked', { errorInDialog: true });
  const cleared = d.attention_cleared;
  if (cleared === 'checked') {
    const ev = [...d.events].reverse().find((e) => e.status === 'checked');
    return <Notice kind="settled" mb="md" title="Needs attention · checked">{ev?.message ?? 'A person checked the device.'}</Notice>;
  }
  if (cleared?.startsWith('superseded:')) {
    return (
      <Notice kind="settled" mb="md" title="Needs attention · a later plan succeeded">
        <Anchor component={Link} to={paths.plan(cleared.slice('superseded:'.length))} size="sm">That plan</Anchor> changed
        and verified the same device(s) afterwards, so this one no longer waits for a check.
      </Notice>
    );
  }
  return (
    <>
      <Notice kind="error" mb="md" title={OUTCOME.recovery_required.title}
        action={<Button size="xs" variant="white" color="red" onClick={() => { setNote(''); mark.reset(); open(); }}>Mark as checked…</Button>}>
        {OUTCOME.recovery_required.text} When it is as it should be, mark the plan as checked: it then no longer waits on Home.
      </Notice>
      <Modal opened={opened} onClose={close} title="Mark as checked">
        <Stack>
          <Textarea label="What did you check?" description="Kept in the plan's events and the audit log."
            placeholder="e.g. console: show running-config matches the file; device saved" autosize minRows={2}
            maxLength={500} value={note} onChange={(e) => setNote(e.currentTarget.value)} data-autofocus />
          <DialogError error={mark.error} />
          <Group align="flex-start" justify="flex-end">
            <Button variant="default" onClick={close} data-autofocus>Cancel</Button>
            <ReasonButton reason="Write at least 5 characters." disabled={note.trim().length < 5} loading={mark.isPending}
              onClick={() => mark.mutate(undefined, { onSuccess: close })}>Mark as checked</ReasonButton>
          </Group>
        </Stack>
      </Modal>
    </>
  );
}

export function DeploymentDetailPage() {
  const { deploymentId = '' } = useParams();
  const [running, setRunning] = useState(false);
  const dep = useDeployment(deploymentId, running);
  const devices = useProjectDevices(dep.data?.project_id ?? '');
  const crumbs = useSystemCrumbs(dep.data?.project_id, 'plans');
  if (!dep.data) return <QueryState isLoading={dep.isLoading} error={dep.error} />;
  const d = dep.data;
  const byId = new Map((devices.data ?? []).map((x) => [x.id, x]));
  const firmwareText: Record<string, string> = {
    succeeded: 'Every upgraded device came back and reports the target firmware version.',
    rolled_back: 'The upgrade did not complete. Every device that was touched runs its previous version; read each target\'s message below before trying again.',
  };
  const dryText: Record<string, { title: string; text: string }> = {
    succeeded: { title: 'Dry run succeeded', text: d.kind === 'firmware'
      ? 'Every device was reached, its identity checked and its running version read. Nothing was changed: run a real plan to upgrade.'
      : 'Every device was reached, its identity checked and its configuration compared. Nothing was changed.' },
    failed: { title: 'Dry run failed', text: 'No device was changed. See events for the reason.' },
    cancelled: { title: 'Dry run cancelled', text: 'No device was changed.' },
  };
  const outcome = d.dry_run && dryText[d.state] && OUTCOME[d.state]
    ? { ...OUTCOME[d.state], ...dryText[d.state] }
    : d.kind === 'first_login' && d.state === 'succeeded'
      ? { ...OUTCOME[d.state], text: 'The unit now has the device\'s login, and UNDM logged in with it. Next: its staging plan, in Stage a system (step 4, Run).' }
    : d.kind === 'firmware' && firmwareText[d.state]
      ? { ...OUTCOME[d.state], title: d.state === 'rolled_back' ? 'Upgrade did not complete' : OUTCOME[d.state].title, text: firmwareText[d.state] }
      : OUTCOME[d.state];
  const steps = d.dry_run ? DRY_STEPS : STEPS;
  const stepOf = d.dry_run ? DRY_STEP_OF : STEP_OF;
  const working = running || RUNNING_STATES.has(d.state);

  return (
    <>
      <PageHeader title={`${planKind(d)} · ${fmtDate(d.created_at)}`} breadcrumbs={crumbs}
        description={`Made by ${d.created_by}${d.approved_by ? ` · approved by ${d.approved_by} at ${fmtDate(d.approved_at)}` : ''}${d.kind === 'firmware'
          && d.window_start ? ` · window ${fmtDate(d.window_start)} – ${fmtDate(d.window_end)} UTC` : ''}`}
        badges={<><StateBadge state={d.state} />{d.allow_downgrade && <Tag tone="warning">Older approved version allowed</Tag>}
          {d.also_secondary && <Tag tone="info">Backup slot too</Tag>}</>}
        actions={<Actions dep={d} onRunning={setRunning} />} />
      {d.staging_id && (
        <Hint mb="md">Step {d.staging_step} of a <Anchor component={Link} to={paths.staging(d.staging_id)} size="xs">staging plan</Anchor>
          {d.staging_step === 1 ? ': the next step runs only after this one has succeeded.'
            : `: it runs only after steps 1–${(d.staging_step ?? 2) - 1} have succeeded.`}</Hint>
      )}
      {working && <Progress d={d} names={byId} />}
      {!working && outcome && d.state !== 'recovery_required' && <Notice kind={outcome.kind} title={outcome.title} mb="md"
        action={nextStep(d, byId)}>{outcome.text}</Notice>}
      {!working && d.state === 'recovery_required' && <AttentionPanel d={d} />}
      <Card withBorder mb="md">
        <Stepper active={stepOf[d.state] ?? 0} size="xs" allowNextStepsSelect={false}
          color={['failed', 'recovery_required', 'rolled_back'].includes(d.state) ? 'red' : undefined}>
          {steps.map((s) => <Stepper.Step key={s} label={s} />)}
        </Stepper>
      </Card>

      <Title order={2} mb="xs">Targets</Title>
      <Accordion variant="separated" multiple mb="lg">
        {d.targets.map((t) => {
          const dev = byId.get(t.device_id);
          return (
            <Accordion.Item key={t.device_id} value={t.device_id}>
              <Accordion.Control>
                <Group justify="space-between" wrap="nowrap" pr="sm">
                  <Group gap="xs">
                    <Text fw={600}>{dev?.name ?? t.device_id}</Text>
                    {dev && <EnvironmentBadge env={dev.environment} />}
                    {t.to_version && <Tag variant="outline" tone="neutral">{t.from_version ?? '?'} → {t.to_version}</Tag>}
                    {t.via && <Text size="xs" c="dimmed">{whereItRan(t, d.via_choice)}</Text>}
                  </Group>
                  <StateBadge state={t.state} />
                </Group>
              </Accordion.Control>
              <Accordion.Panel>
                <Stack gap="xs">
                  {t.message && <Text size="sm" c={t.state.includes('fail') || t.state.includes('manual') ? 'red' : undefined}>{t.message}</Text>}
                  {/* Why its file request did not arrive: this PC and the BFW's files (D-147, D-148). */}
                  {d.events.filter((e) => e.device_id === t.device_id && e.message.startsWith('Checked ')).map((e) => (
                    <CheckLine key={e.seq} message={e.message} ok={e.status === 'ok'} />))}
                  {t.credential_after_ref_id && (
                    <Text size="xs" c="dimmed">After loading, UNDM logs in with the login chosen for this file and keeps it for the device.</Text>
                  )}
                  {t.secret_refs && Object.keys(t.secret_refs).length > 0 && (
                    <Text size="xs" c="dimmed">{Object.keys(t.secret_refs).length} secret setting(s) filled from the stored logins when sent (values are never shown).</Text>
                  )}
                  <Text size="sm">
                    <Anchor component={Link} to={paths.device(t.device_id)}>Device</Anchor>
                    {t.config_version_id && <>{' · '}<Anchor component={Link} to={paths.device(t.device_id, 'files', t.config_version_id)}>configuration sent</Anchor></>}
                    {t.backup_version_id && <>{' · '}<Anchor component={Link} to={paths.device(t.device_id, 'files', t.backup_version_id)}>backup before</Anchor></>}
                    {t.after_version_id && <>{' · '}<Anchor component={Link} to={paths.device(t.device_id, 'files', t.after_version_id)}>afterwards</Anchor></>}
                  </Text>
                  {t.after_version_id && <AfterConfig afterId={t.after_version_id} sentId={t.config_version_id} />}
                  {d.kind === 'configuration' && <><Text size="sm" fw={600}>Proposed change</Text><DiffView diff={t.diff} /></>}
                </Stack>
              </Accordion.Panel>
            </Accordion.Item>
          );
        })}
      </Accordion>

      <Group justify="space-between" mb="xs">
        <Title order={2}>Events ({d.events.length})</Title>
        <CopyButton value={d.events.map((e) => `${fmtDate(e.timestamp)}  ${e.stage}${e.device_id ? ` · ${byId.get(e.device_id)?.name ?? ''}` : ''} — ${e.status}: ${e.message}`).join('\n')}>
          {({ copied, copy }) => <Button size="xs" variant="light" onClick={copy}>{copied ? 'Copied' : 'Copy events as text'}</Button>}
        </CopyButton>
      </Group>
      <EventList events={d.events} names={byId} />
    </>
  );
}
