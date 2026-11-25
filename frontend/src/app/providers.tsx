import { QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';

import { ThemeProvider } from '@/app/theme';
import { ToastProvider } from '@/components/Toaster';

/** Erro de token ausente dispara um evento que o DevTokenGate (só em dev) escuta. */
export const TOKEN_REQUIRED_EVENT = 'ac:token-required';

const queryClient = new QueryClient({
  queryCache: new QueryCache({
    onError: (error) => {
      const code = (error as { code?: string } | null)?.code;
      if (code === 'security.missing_token') {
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
        <ToastProvider>{children}</ToastProvider>
      </ThemeProvider>
    </QueryClientProvider>
  );
}
