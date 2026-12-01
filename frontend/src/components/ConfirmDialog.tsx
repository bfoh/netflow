import { Button, Group, Modal, Stack, Text, TextInput } from '@mantine/core';
import { type ReactNode, useState } from 'react';

import { Notice } from './Notice';
import { ReasonButton } from './ReasonButton';

/** An error shown inside the dialog that caused it, so it cannot be missed or lost. */
export function DialogError({ error }: { error: Error | null | undefined }) {
  if (!error) return null;
  return (
    <Notice kind="error" title="That did not work" compact>
      <span style={{ whiteSpace: 'pre-wrap' }}>{error.message}</span>
    </Notice>
  );
}

export interface ConfirmRequest {
  title: string;
  message: ReactNode;
  confirmLabel: string;
  /** red for destructive or device-changing actions (default), otherwise e.g. 'blue'. */
  color?: string;
  /** If set, the person must type this text before the action is allowed. */
  typed?: string;
  /** May return a promise; an error it throws is shown in the dialog, which stays open. */
  onConfirm: () => unknown;
  /** The button that closes without acting (default "Cancel"). */
  cancelLabel?: string;
}

export function ConfirmDialog({ req, onClose }: { req: ConfirmRequest; onClose: () => void }) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const ready = !req.typed || text.trim() === req.typed;
  const go = async () => {
    setBusy(true);
    setError(null);
    try {
      await req.onConfirm();
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e : new Error(String(e)));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened onClose={onClose} title={req.title}>
      <Stack>
        <Text size="sm" component="div">{req.message}</Text>
        {req.typed && (
          <TextInput label={`Type ${req.typed} to confirm`} value={text} data-autofocus
            onChange={(e) => setText(e.currentTarget.value)} autoComplete="off" />
        )}
        <DialogError error={error} />
        <Group align="flex-start" justify="flex-end">
          {/* Focus starts on the safe choice unless a name must be typed (WCAG 2.4.3). */}
          <Button variant="default" onClick={onClose} data-autofocus={req.typed ? undefined : true}>{req.cancelLabel ?? 'Cancel'}</Button>
          <ReasonButton reason={req.typed ? `Type ${req.typed} first.` : null} color={req.color ?? 'red'} disabled={!ready} loading={busy} onClick={() => void go()}>{req.confirmLabel}</ReasonButton>
        </Group>
      </Stack>
    </Modal>
  );
}
