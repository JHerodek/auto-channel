// Cartões de conta e cota (F5-T11, passo 3): status, barra de cota e avisos por rede.
import { Link } from 'react-router-dom';

import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { QueryError } from '@/components/QueryError';
import { Skeleton } from '@/components/Skeleton';
import { t } from '@/lib/i18n';

import {
  FOCUS_RING,
  NO_NATIVE_SCHEDULE,
  PLATFORMS_PATH,
  formatTime,
  platformBadge,
  platformName,
} from './shared';

type Account = components['schemas']['AccountOut'];
type Unavailable = components['schemas']['UnavailableOut'];

function AccountCard({
  account,
  slug,
  timeZone,
}: {
  account: Account;
  slug: string;
  timeZone: string;
}) {
  const name = platformName(account.platform);
  const quota = account.quota;
  const percent = quota && quota.limit > 0 ? Math.min(100, (quota.used / quota.limit) * 100) : 0;

  return (
    <article className="flex h-full flex-col gap-3 rounded-[var(--radius-card)] border border-border bg-surface p-4">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="flex items-center gap-2 font-medium text-text">
            <span aria-hidden="true" className="rounded bg-surface-2 px-1 font-mono text-xs">
              {platformBadge(account.platform)}
            </span>
            {name}
          </h3>
          {account.label ? <p className="text-sm text-muted">{account.label}</p> : null}
        </div>
        <span className="text-sm font-medium text-text">
          {t(`distribution.accountStatus.${account.status}`)}
        </span>
      </header>

      {quota ? (
        <div className="space-y-1">
          <div
            role="progressbar"
            aria-label={t('distribution.quota.label').replace('{platform}', name)}
            aria-valuemin={0}
            aria-valuemax={quota.limit}
            aria-valuenow={quota.used}
            aria-valuetext={t('distribution.quota.value')
              .replace('{used}', String(quota.used))
              .replace('{limit}', String(quota.limit))}
            className="h-2 w-full overflow-hidden rounded-full bg-surface-2"
          >
            <div className="h-full bg-accent" style={{ width: `${String(percent)}%` }} />
          </div>
          <p className="text-xs text-muted">
            {t('distribution.quota.value')
              .replace('{used}', String(quota.used))
              .replace('{limit}', String(quota.limit))}
            {quota.resets_at
              ? ` · ${t('distribution.quota.resets').replace('{time}', formatTime(quota.resets_at, timeZone))}`
              : ''}
          </p>
        </div>
      ) : null}

      {account.platform === 'tiktok' ? (
        <p className="text-sm text-warning-fg">{t('distribution.warning.tiktokAudit')}</p>
      ) : null}
      {NO_NATIVE_SCHEDULE.has(account.platform) ? (
        <p className="text-sm text-muted">{t('distribution.warning.noNativeSchedule')}</p>
      ) : null}

      {account.status === 'revoked' ? (
        <Link
          to={`/p/${slug}/settings/accounts`}
          className={`self-start rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text ${FOCUS_RING}`}
        >
          {t('distribution.reconnect')}
        </Link>
      ) : null}
    </article>
  );
}

function UnavailableCard({ item }: { item: Unavailable }) {
  return (
    <article className="flex h-full flex-col gap-2 rounded-[var(--radius-card)] border border-dashed border-border p-4">
      <h3 className="flex items-center gap-2 font-medium text-text">
        <span aria-hidden="true" className="rounded bg-surface-2 px-1 font-mono text-xs">
          {platformBadge(item.platform)}
        </span>
        {platformName(item.platform)}
      </h3>
      <p className="text-sm font-medium text-muted">{t('distribution.unavailable')}</p>
      <p className="text-sm text-muted">{item.reason || t('distribution.unavailable.body')}</p>
    </article>
  );
}

export function AccountsPanel({
  projectId,
  slug,
  timeZone,
}: {
  projectId: string;
  slug: string;
  timeZone: string;
}) {
  const platforms = api.useQuery('get', PLATFORMS_PATH, {
    params: { path: { project_id: projectId } },
  });

  if (platforms.isError) {
    return (
      <QueryError
        message={t('distribution.accounts.loadError')}
        onRetry={() => void platforms.refetch()}
      />
    );
  }
  if (platforms.isPending) {
    return <Skeleton rows={2} label={t('distribution.accounts.loading')} />;
  }

  const { accounts, unavailable } = platforms.data;
  return (
    <section aria-labelledby="distribution-accounts" className="space-y-3">
      <h2 id="distribution-accounts" className="text-base font-semibold">
        {t('distribution.accounts.title')}
      </h2>
      {accounts.length === 0 ? (
        <p className="text-sm text-muted">{t('distribution.accounts.empty')}</p>
      ) : (
        <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {accounts.map((account) => (
            <li key={account.id}>
              <AccountCard account={account} slug={slug} timeZone={timeZone} />
            </li>
          ))}
        </ul>
      )}
      {unavailable.length > 0 ? (
        <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {unavailable.map((item) => (
            <li key={item.platform}>
              <UnavailableCard item={item} />
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
