import { t } from '@/lib/i18n';

/** Esqueleto de carregamento: blocos cinza pulsantes (parados com movimento reduzido). */
export function Skeleton({ rows = 3, label }: { rows?: number; label?: string }) {
  return (
    <div role="status" aria-busy="true" aria-label={label ?? t('app.loading')}>
      {Array.from({ length: rows }, (_, index) => (
        <div
          key={index}
          aria-hidden="true"
          className="mb-2 h-10 animate-pulse rounded-[var(--radius-control)] bg-surface-2 motion-reduce:animate-none"
        />
      ))}
    </div>
  );
}
