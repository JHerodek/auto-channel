import { t } from '@/lib/i18n';

export type JobStatusName = 'queued' | 'leased' | 'succeeded' | 'failed' | 'dead';

// Cor + ícone + texto: nunca só cor (FRONTEND §4, acessibilidade).
const STATUS: Record<JobStatusName, { icon: string; color: string; key: string }> = {
  queued: { icon: '○', color: 'text-muted', key: 'status.queued' },
  leased: { icon: '◐', color: 'text-accent-fg', key: 'status.leased' },
  succeeded: { icon: '✓', color: 'text-success-fg', key: 'status.succeeded' },
  failed: { icon: '✕', color: 'text-danger-fg', key: 'status.failed' },
  dead: { icon: '■', color: 'text-danger-fg', key: 'status.dead' },
};

export function StatusBadge({ status }: { status: JobStatusName }) {
  const entry = STATUS[status];
  return (
    <span className={`inline-flex items-center gap-1 text-sm font-medium ${entry.color}`}>
      <span aria-hidden="true">{entry.icon}</span>
      <span>{t(entry.key)}</span>
    </span>
  );
}
