import type { ReactNode } from 'react';

interface StatCardProps {
  label: string;
  value: string;
  /** Variação em % contra o período anterior; `null` quando não há base de comparação. */
  deltaPct?: number | null;
  /** Texto de apoio, ex.: "estimativa". */
  hint?: string;
  icon?: ReactNode;
}

const NUMBER = new Intl.NumberFormat('pt-BR', {
  maximumFractionDigits: 1,
  signDisplay: 'exceptZero',
});

/**
 * Cartão de indicador (UI-UX). A variação traz sinal e texto (`+12,0%` / `−3,0%`), nunca só cor.
 */
export function StatCard({ label, value, deltaPct = null, hint, icon }: StatCardProps) {
  const hasDelta = typeof deltaPct === 'number';
  const negative = hasDelta && deltaPct < 0;
  const deltaText = hasDelta ? `${NUMBER.format(deltaPct).replace('-', '−')}%` : null;
  return (
    <div className="flex flex-col gap-1 rounded-[var(--radius-card)] border border-border bg-surface p-4">
      <div className="flex items-center justify-between gap-2 text-sm text-muted">
        <span>{label}</span>
        {icon ? <span aria-hidden="true">{icon}</span> : null}
      </div>
      <p className="text-2xl font-semibold text-text">{value}</p>
      {deltaText !== null ? (
        <p className={negative ? 'text-sm text-danger-fg' : 'text-sm text-success-fg'}>
          <span>{deltaText}</span>
          <span className="sr-only">
            {negative
              ? ' em relação ao período anterior, queda'
              : ' em relação ao período anterior, alta'}
          </span>
        </p>
      ) : null}
      {hint ? <p className="text-xs text-muted">{hint}</p> : null}
    </div>
  );
}
