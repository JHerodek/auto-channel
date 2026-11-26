import { useEffect } from 'react';
import type { ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router-dom';

import { SESSION_EXPIRED_EVENT, api } from '@/api/client';
import { t } from '@/lib/i18n';

/** Se o login está ligado e a sessão não existe (ou expirou), leva para /login (F0-T26). */
export function AuthGuard({ children }: { children: ReactNode }) {
  const location = useLocation();
  const status = api.useQuery('get', '/api/v1/auth/status', undefined, {
    refetchOnMount: 'always',
  });
  const { refetch } = status;

  // Uma chamada recebeu 401 `auth.session_required`: confere o estado e, se for o caso, redireciona.
  useEffect(() => {
    const onExpired = () => {
      void refetch();
    };
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);
    return () => {
      window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
    };
  }, [refetch]);

  if (status.isPending) return <p className="p-4 text-sm text-muted">{t('app.loading')}</p>;
  // Painel online sem senha (perfil hybrid, F6-T05): o status vem com login desligado e sem sessão.
  // No desktop a sessão é sempre "autenticada" quando o login está desligado, então isto não muda nada.
  if (
    status.data?.login_enabled === false &&
    !status.data.authenticated &&
    location.pathname !== '/setup'
  ) {
    return <Navigate to="/setup" replace />;
  }
  if (status.data?.login_enabled && !status.data.authenticated && location.pathname !== '/login') {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  return <>{children}</>;
}
