import { QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';

import { DevTokenNotice } from '@/app/DevTokenGate';
import { markTokenRequired } from '@/app/tokenRequired';
import { ThemeProvider } from '@/app/theme';
import { ToastProvider } from '@/components/Toaster';

/** Evento disparado quando uma consulta falha por token ausente (mantido para quem escuta direto). */
export const TOKEN_REQUIRED_EVENT = 'ac:token-required';

const queryClient = new QueryClient({
  queryCache: new QueryCache({
    onError: (error) => {
      const code = (error as { code?: string } | null)?.code;
      if (code === 'security.missing_token' || code === 'security.invalid_token') {
        markTokenRequired();
        window.dispatchEvent(new Event(TOKEN_REQUIRED_EVENT));
      }
    },
  }),
  defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } },
});

export function Providers({
  children,
  client = queryClient,
}: {
  children: ReactNode;
  client?: QueryClient;
}) {
  return (
    <QueryClientProvider client={client}>
      <ThemeProvider>
        <ToastProvider>
          {children}
          <DevTokenNotice />
        </ToastProvider>
      </ThemeProvider>
    </QueryClientProvider>
  );
}
