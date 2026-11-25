import { t } from '@/lib/i18n';

/** "sem dados" com a explicação (para leitor de tela e no `title`); zero real não passa por aqui. */
export function NoData({ hint }: { hint: string }) {
  return (
    <span title={hint} className="text-muted">
      {t('revenue.card.noData')}
      <span className="sr-only"> ({hint})</span>
    </span>
  );
}
