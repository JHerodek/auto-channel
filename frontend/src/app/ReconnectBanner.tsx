import { Link } from 'react-router-dom';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

/** Aviso persistente quando a KEK mudou e as credenciais precisam ser conectadas de novo (F2-T14). */
export function ReconnectBanner() {
  const status = api.useQuery('get', '/api/v1/system/status', {}, { retry: false });
  if (!status.data?.credentials_need_reconnect) return null;
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center justify-between gap-3 border-b border-border bg-surface px-4 py-2 text-sm md:pl-20 xl:pl-60"
    >
      <p>{t('reconnect.message')}</p>
      <Link
        to="/settings/providers"
        className="rounded-[var(--radius-control)] border border-border px-3 py-1 font-medium underline-offset-2 hover:underline"
      >
        {t('reconnect.action')}
      </Link>
    </div>
  );
}
