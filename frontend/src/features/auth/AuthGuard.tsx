import type { ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router-dom';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

/** Se o login está ligado e a sessão não existe, leva para /login (F0-T26). */
export function AuthGuard({ children }: { children: ReactNode }) {
  const location = useLocation();
  const status = api.useQuery('get', '/api/v1/auth/status', undefined, {
    refetchOnMount: 'always',
  });

  if (status.isPending) return <p className="p-4 text-sm text-muted">{t('app.loading')}</p>;
  if (status.data?.login_enabled && !status.data.authenticated && location.pathname !== '/login') {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  return <>{children}</>;
}
