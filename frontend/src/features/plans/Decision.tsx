import { Button, Group, Modal, Stack } from '@mantine/core';
import { type ReactNode, useState } from 'react';

import { DialogError } from '../../components/ConfirmDialog';
import { Hint } from '../../components/Hint';
import { Notice } from '../../components/Notice';
import { ReasonButton } from '../../components/ReasonButton';
import { SafetyHint } from '../../components/SafetyHint';
import { useAction, usePolicy } from '../../hooks/queries';
import { getActor } from '../../services/api';
import { ApproveFields } from './ApproveFields';
import { approveAlone, DECISION_LABEL, type DecisionMode, needsSecondPerson, soloOffered } from './soloApproval';
import { defaultWindow, windowBody, windowProblem } from './window';

export interface DecisionProps {
  mode: DecisionMode;
  /** What happens, in words (a list of steps or one sentence). */
  what: ReactNode;
  /** The plan's devices and whether each is real equipment. */
  devices: { name: string; real: boolean }[];
  /** A firmware step waits for approval (it needs a window). */
  firmwareToApprove: boolean;
  /** A firmware step is still to run (it needs the firmware switch). */
  firmwareToRun: boolean;
  maker: string | undefined;
  /** A dry run only reads: no safety switch, nothing to approve. */
  readOnly?: boolean;
  approve: (window?: ReturnType<typeof windowBody>) => Promise<unknown>;
  run: () => Promise<unknown>;
  done: { approve: string; run: string };
  /** Said before running, e.g. where a device on a live site is changed (D-144). */
  extra?: ReactNode;
  onDone: () => void;
  onCancel: () => void;
}

/**
 * The one decision on a plan (D-121, D-141): what will happen, the real devices named, the
 * safety switch (with its in-place turn-on), the window and who approves. The same for a
 * staging plan (wizard, staging page, Check and run) and a single plan. The server still
 * enforces every rule.
 */
export function DecisionBody({ mode, what, devices, firmwareToApprove, firmwareToRun, maker, readOnly = false, approve, run, done, extra, onDone, onCancel }: DecisionProps) {
  const policy = usePolicy();
  const p = policy.data;
  const actor = getActor();
  const approving = mode !== 'run';
  const running = mode !== 'approve';
  const [win, setWin] = useState(defaultWindow);
  const [solo, setSolo] = useState(false);
  const realNames = devices.filter((d) => d.real).map((d) => d.name);
  const real = !readOnly && realNames.length > 0;
  const allowed = !real || (!!p?.enable_real_device_writes && (!firmwareToRun || !!p?.enable_real_device_firmware));
  const who = { firmware: firmwareToApprove, maker, actor };
  const second = approving && needsSecondPerson(p, who);
  const offered = approving && soloOffered(p, who);
  const blocked = approving && firmwareToApprove && windowProblem(win) ? 'Correct the window first.'
    : second && !(offered && solo) ? (offered ? 'Tick “I am staging alone”, or let a second person approve it.' : 'A second person must approve it.')
      : running && !allowed ? 'Turn the safety switch on first (above).'
        : null;
  const go = useAction(async () => {
    if (approving) {
      const call = () => approve(firmwareToApprove ? windowBody(win) : undefined);
      await (second && solo ? approveAlone(call) : call());
    }
    if (running) await run();
  }, running ? done.run : done.approve, { errorInDialog: true });
  const label = readOnly && mode === 'run' ? 'Run dry run' : DECISION_LABEL[mode];
  return (
    <Stack>
      {what}
      {running && (real
        ? <Notice kind="caution" compact title={`${realNames.length === 1 ? 'A real device' : `${realNames.length} real devices`} will be changed`}>
            {realNames.join(', ')}: equipment on your bench, not a simulation.</Notice>
        : <Hint>{readOnly ? 'A dry run only reads from the devices.'
          : devices.length === 1 ? `${devices[0].name} is simulated: nothing real is touched.`
            : 'Every device in this plan is simulated: nothing real is touched.'}</Hint>)}
      {running && !readOnly && extra}
      {running && <SafetyHint real={real} firmware={firmwareToRun} />}
      {approving && <ApproveFields firmware={firmwareToApprove} window={win} onWindow={setWin} maker={maker} actor={actor}
        second={second} soloOffered={offered} solo={solo} onSolo={setSolo} />}
      <DialogError error={go.error} />
      <Group justify="flex-end" align="flex-start">
        <Button variant="default" onClick={onCancel} data-autofocus>Cancel</Button>
        <ReasonButton color={running ? (readOnly ? 'indigo' : 'orange') : undefined} disabled={!!blocked} reason={blocked}
          loading={go.isPending} onClick={() => go.mutate(undefined, { onSuccess: onDone })}>{label}</ReasonButton>
      </Group>
    </Stack>
  );
}

/** The decision in its own dialog. */
export function DecisionDialog({ opened, onClose, title, ...body }: Omit<DecisionProps, 'onCancel'> & {
  opened: boolean; onClose: () => void; title: string;
}) {
  return (
    <Modal opened={opened} onClose={onClose} size="lg" title={title}>
      {opened && <DecisionBody {...body} onCancel={onClose} onDone={() => { onClose(); body.onDone(); }} />}
    </Modal>
  );
}
