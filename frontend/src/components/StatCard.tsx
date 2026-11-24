import { t } from '@/lib/i18n';

interface StatCardProps {
  title: string;
  value: string;
  /** Variação percentual contra o período anterior; `null` quando não há base de comparação. */
  delta?: number | null | undefined;
  /** Anel de progresso opcional, de 0 a 100. */
  ring?: number;
}

const PERCENT = new Intl.NumberFormat('pt-BR', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});

/** Texto da variação com sinal explícito (+, − ou =), para não depender só de cor. */
export function formatDelta(delta: number): string {
  const magnitude = PERCENT.format(Math.abs(delta));
  if (delta > 0) return `+${magnitude}%`;
  if (delta < 0) return `−${magnitude}%`;
  return `${magnitude}%`;
}

/** Cartão de métrica (FRONTEND §7): título, valor, variação com ícone e sinal, anel opcional. */
export function StatCard({ title, value, delta, ring }: StatCardProps) {
  const hasDelta = delta !== undefined && delta !== null;
  const tone =
    !hasDelta || delta === 0 ? 'text-muted' : delta > 0 ? 'text-success-fg' : 'text-danger-fg';
  const icon = !hasDelta || delta === 0 ? '' : delta > 0 ? '▲' : '▼';

  return (
    <section
      aria-label={title}
      className="flex flex-col gap-2 rounded-[var(--radius-card)] border border-border bg-surface p-[1.4rem] shadow-sm dark:shadow-none"
    >
      <div className="flex items-start justify-between gap-3">
        <h2 className="text-sm text-muted">{title}</h2>
        {ring !== undefined ? (
          <svg width="36" height="36" viewBox="0 0 36 36" aria-hidden="true">
            <circle
              cx="18"
              cy="18"
              r="15"
              fill="none"
              className="stroke-surface-2"
              strokeWidth="4"
            />
            <circle
              cx="18"
              cy="18"
              r="15"
              fill="none"
              className="stroke-accent"
              strokeWidth="4"
              strokeLinecap="round"
              strokeDasharray={`${((Math.min(Math.max(ring, 0), 100) / 100) * 94.25).toFixed(2)} 94.25`}
              transform="rotate(-90 18 18)"
            />
          </svg>
        ) : null}
      </div>
      <p className="text-[28px] font-semibold text-text">{value}</p>
      <p className={`text-sm ${tone}`}>
        {hasDelta ? (
          <>
            <span aria-hidden="true">{icon} </span>
            {formatDelta(delta)} <span className="text-muted">{t('analytics.delta.previous')}</span>
          </>
        ) : (
          <span className="text-muted">{t('analytics.delta.none')}</span>
        )}
      </p>
    </section>
  );
}
