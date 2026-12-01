import { List, Modal, Text } from '@mantine/core';

import { api } from '../../services/api';
import type { Deployment, Device } from '../../types/api';
import { DecisionBody } from '../plans/Decision';
import { DECISION_LABEL, type DecisionMode } from '../plans/soloApproval';
import { stepTitle } from './staging';
import { LiveSiteHint } from '../plans/LiveSiteHint';

export type ApproveRunMode = DecisionMode;

/**
 * The one decision on a staging plan (D-121, D-141), the same in the wizard, on the staging
 * plan page and in "Check and run": the shared plan decision with the plan's steps listed.
 */
export function ApproveRunBody({ stagingId, steps, device, mode, onDone, onCancel }: {
  stagingId: string; steps: Deployment[]; device: Device | undefined; mode: ApproveRunMode;
  onDone: () => void; onCancel: () => void;
}) {
  const todo = steps.filter((s) => s.state !== 'succeeded');
  return (
    <DecisionBody mode={mode} maker={steps[0]?.created_by}
      what={<div>
        <Text size="sm" fw={600} mb={4}>What happens</Text>
        <List size="sm" spacing={2}>{todo.map((s) => <List.Item key={s.id}>{stepTitle(s)}</List.Item>)}</List>
      </div>}
      devices={[{ name: device?.name ?? 'This device', real: !!device && device.environment !== 'simulated' }]}
      firmwareToApprove={steps.some((s) => s.kind === 'firmware' && s.state === 'awaiting_approval')}
      firmwareToRun={steps.some((s) => s.kind === 'firmware' && s.state !== 'succeeded')}
      approve={(w) => api.approveStaging(stagingId, w)} run={() => api.executeStaging(stagingId)}
      done={{ run: 'Started: the steps run one after the other on the server', approve: 'Approved: every step can run' }}
      extra={device && <LiveSiteHint device={device} />}
      onDone={onDone} onCancel={onCancel} />
  );
}

/** The decision in its own dialog. */
export function ApproveRunDialog({ opened, onClose, onDone, ...body }: {
  opened: boolean; onClose: () => void; onDone?: () => void;
  stagingId: string; steps: Deployment[]; device: Device | undefined; mode: ApproveRunMode;
}) {
  return (
    <Modal opened={opened} onClose={onClose} size="lg"
      title={`${DECISION_LABEL[body.mode]}${body.device ? `: ${body.device.name}` : ''}`}>
      {opened && <ApproveRunBody {...body} onCancel={onClose} onDone={() => { onClose(); onDone?.(); }} />}
    </Modal>
  );
}
