import { t } from '@/lib/i18n';

/** Erro de carregamento com causa e ação (UI-UX: erro = o que houve + o que fazer). */
export function QueryError({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div
      role="alert"
      className="space-y-2 rounded-[var(--radius-control)] border border-border p-3 text-sm"
    >
      <p className="text-danger-fg">{message}</p>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="rounded-[var(--radius-control)] border border-border px-3 py-1"
        >
          {t('app.retry')}
        </button>
      )}
    </div>
  );
}
