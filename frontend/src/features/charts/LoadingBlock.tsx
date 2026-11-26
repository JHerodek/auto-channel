import { t } from '@/lib/i18n';

/** Esqueleto de carga: bloco pulsante com texto só para leitor de tela. */
export function LoadingBlock({
  className = 'h-24',
  label,
}: {
  className?: string;
  label?: string;
}) {
  return (
    <div role="status" aria-busy="true" className="w-full">
      <span className="sr-only">{label ?? t('app.loading')}</span>
      <div
        aria-hidden="true"
        className={`w-full animate-pulse rounded-[var(--radius-card)] bg-surface-2 ${className}`}
      />
    </div>
  );
}
