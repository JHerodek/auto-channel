import type { ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router-dom';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

/** Sem onboarding concluído, qualquer tela leva ao assistente (F0-T17b). */
export function OnboardingGate({ children }: { children: ReactNode }) {
  const location = useLocation();
  const status = api.useQuery('get', '/api/v1/system/onboarding');

  if (status.isPending) return <p className="p-4 text-sm text-muted">{t('app.loading')}</p>;
  // Só redireciona com o status carregado: se a API falhar, o app não fica bloqueado.
  if (status.data && !status.data.completed && location.pathname !== '/onboarding') {
    return <Navigate to="/onboarding" replace />;
  }
  return <>{children}</>;
}
