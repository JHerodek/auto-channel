// Feed de atividade da Visão Geral (ficha F4-T08): jobs que terminaram, alimentado pelo SSE.
import { t } from '@/lib/i18n';

import type { ActivityDraft } from './overviewRules';

export interface ActivityItem extends ActivityDraft {
  id: number;
}

const TIME = new Intl.DateTimeFormat('pt-BR', {
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
});

export function ActivityFeed({ items }: { items: ActivityItem[] }) {
  return (
    <section aria-labelledby="feed-title" className="flex flex-col gap-2">
      <h2 id="feed-title" className="text-lg font-medium text-text">
        {t('overview.feed.title')}
      </h2>
      {/* A região fica sempre montada: leitores de tela só anunciam o que entra depois dela. */}
      <ol aria-live="polite" aria-relevant="additions" className="flex flex-col gap-1 text-sm">
        {items.map((item) => (
          <li key={item.id} className="flex gap-3 text-text">
            <time dateTime={item.at.toISOString()} className="shrink-0 text-muted">
              {TIME.format(item.at)}
            </time>
            <span className={item.tone === 'error' ? 'font-medium text-danger-fg' : undefined}>
              {item.text}
            </span>
          </li>
        ))}
      </ol>
      {items.length === 0 ? <p className="text-sm text-muted">{t('overview.feed.empty')}</p> : null}
    </section>
  );
}
