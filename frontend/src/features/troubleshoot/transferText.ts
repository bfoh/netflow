import type { TransferCheck } from '../../types/api';

/** The whole result as text, to paste into a message to the team. */
export function transferCheckText(r: TransferCheck): string {
  const lines = [`File transfers to ${r.device} (${r.address ?? 'no network address'}, this PC ${r.pc_address ?? 'no route'}):`,
    `This PC: ${r.pc.text}`];
  if (r.pc.command) lines.push(`Command (PowerShell as administrator): ${r.pc.command}`);
  lines.push(`The BFW's files: ${r.bfw.text}`);
  if (r.bfw.notes?.length) lines.push(`UNDM assumes: ${r.bfw.notes.join('; ')}.`);
  if (r.summary) lines.push(r.summary);
  return lines.join('\n');
}
