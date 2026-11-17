import { api } from '@/api/client';
import { t } from '@/lib/i18n';

/** Buckets do rate limiter: tokens disponíveis e uso diário (F0-T14). */
export function BucketsPanel() {
  const buckets = api.useQuery('get', '/api/v1/rate-buckets');
  const rows = buckets.data ?? [];

  return (
    <section aria-labelledby="buckets-title" className="space-y-2">
      <h2 id="buckets-title" className="text-base font-semibold">
        {t('queue.buckets')}
      </h2>
      {rows.length === 0 ? (
        <p className="text-sm text-muted">{t('queue.bucketsEmpty')}</p>
      ) : (
        <ul className="space-y-2">
          {rows.map((bucket) => (
            <li
              key={bucket.rate_key}
              className="rounded-[var(--radius-control)] border border-border p-3 text-sm"
            >
              <p className="font-mono">{bucket.rate_key}</p>
              <p className="text-muted">
                {t('queue.tokens')}: {bucket.tokens_available.toFixed(2)}
                {bucket.day_limit !== null
                  ? ` · ${t('queue.dayUsed')}: ${String(bucket.day_used)}/${String(bucket.day_limit)}`
                  : ''}
              </p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
