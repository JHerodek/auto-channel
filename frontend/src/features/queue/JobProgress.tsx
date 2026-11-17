import { t } from '@/lib/i18n';

/** Barra de progresso de um job (0 a 1). `aria-live` anuncia as mudanças para leitores de tela. */
export function JobProgress({ value, message }: { value: number | null; message: string | null }) {
  const percent = Math.round((value ?? 0) * 100);
  return (
    <div className="min-w-[8rem] space-y-1" aria-live="polite">
      <div
        role="progressbar"
        aria-label={t('queue.progress')}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        className="h-2 w-full overflow-hidden rounded-full bg-surface-2"
      >
        <div className="h-full bg-accent" style={{ width: `${String(percent)}%` }} />
      </div>
      {message && <p className="text-xs text-muted">{message}</p>}
    </div>
  );
}
