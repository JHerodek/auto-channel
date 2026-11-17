import { urlOf } from '@/lib/text';
import { QueryClient } from '@tanstack/react-query';
import { RouterProvider } from 'react-router-dom';
import { render } from '@testing-library/react';

import { Providers } from '@/app/providers';
import { createTestRouter } from '@/app/router';

export interface FakeBackend {
  theme: 'light' | 'dark' | 'system';
}

/** fetch falso: /api/v1/me e /api/v1/projects; registra PATCH para os testes. */
export interface FakeProject {
  id: string;
  name: string;
  slug: string;
  accent_color: string | null;
}

export function fakeFetch(
  state: FakeBackend,
  patches: unknown[] = [],
  projects: FakeProject[] = [],
) {
  return async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    // URLs relativas (como as do cliente) precisam de base no jsdom.
    const raw = urlOf(input);
    const url = new URL(raw, 'http://localhost').pathname;
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    const text =
      input instanceof Request
        ? await input.clone().text()
        : typeof init?.body === 'string'
          ? init.body
          : '';
    if (url === '/api/v1/me' && method === 'PATCH') {
      const body = JSON.parse(text || '{}') as { theme?: FakeBackend['theme'] };
      patches.push(body);
      if (body.theme) state.theme = body.theme;
      return json({ name: 'Dono', theme: state.theme, locale: 'pt-BR' });
    }
    if (url === '/api/v1/me') {
      return json({ name: 'Dono', theme: state.theme, locale: 'pt-BR' });
    }
    if (url === '/api/v1/auth/status') {
      return json({ login_enabled: false, authenticated: true });
    }
    if (url === '/api/v1/system/onboarding') {
      return json({ has_gemini_key: true, project_count: 1, completed: true });
    }
    if (url.startsWith('/api/v1/projects')) {
      return json({ items: projects, next_cursor: null });
    }
    return json({ code: 'not_found' }, 404);
  };
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

export function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createTestRouter([path]);
  const utils = render(
    <Providers client={client}>
      <RouterProvider router={router} />
    </Providers>,
  );
  return { ...utils, router };
}
