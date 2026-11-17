import type { ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router-dom';

import { api } from '@/api/client';

/** Sem chave Gemini ou sem projeto, qualquer rota vai para o assistente; completo, ele sai. */
export function OnboardingGuard({ children }: { children: ReactNode }) {
  const location = useLocation();
  const status = api.useQuery('get', '/api/v1/system/onboarding');
  if (status.isPending) return null;
  const onOnboarding = location.pathname === '/onboarding';
  if (!status.data?.completed && !onOnboarding) {
    return <Navigate to="/onboarding" replace />;
  }
  if (status.data?.completed && onOnboarding) {
    return <Navigate to="/" replace />;
  }
  return <>{children}</>;
}
