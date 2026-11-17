import { QueryClient } from '@tanstack/react-query';
import { RouterProvider } from 'react-router-dom';
import { render } from '@testing-library/react';

import { Providers } from '@/app/providers';
import { createTestRouter } from '@/app/router';

export interface FakeBackend {
  theme: 'light' | 'dark' | 'system';
  /** Onboarding concluído (padrão: sim, para as telas de shell não serem redirecionadas). */
  completed?: boolean;
}

export interface RecordedCall {
  method: string;
  path: string;
  body: unknown;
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
  calls: RecordedCall[] = [],
) {
  return async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    // URLs relativas (como as do cliente) precisam de base no jsdom.
    const raw = input instanceof Request ? input.url : String(input);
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
    if (url.startsWith('/api/v1/projects') && method === 'POST') {
      const body = JSON.parse(text || '{}') as { name?: string };
      calls.push({ method, path: url, body });
      if (body.name === 'Erro') {
        return json({ title: 'Slug já existe', code: 'project.slug_taken', detail: 'x' }, 409);
      }
      // Com o primeiro projeto criado, o onboarding fica completo (como no backend).
      state.completed = true;
      return json({ id: '9', name: body.name, slug: 'novo-canal' }, 201);
    }
    if (url.startsWith('/api/v1/projects')) {
      return json({ items: projects, next_cursor: null });
    }
    if (url === '/api/v1/system/onboarding') {
      const done = state.completed ?? true;
      return json({ has_gemini_key: done, project_count: done ? 1 : 0, completed: done });
    }
    if (url === '/api/v1/credentials' && method === 'POST') {
      const body = JSON.parse(text || '{}') as { secret?: string };
      calls.push({ method, path: url, body });
      return json(
        { id: '1', provider: 'gemini', last4: (body.secret ?? '').slice(-4), status: 'active' },
        201,
      );
    }
    if (url === '/api/v1/settings/voice' && method === 'PUT') {
      const body = JSON.parse(text || '{}') as Record<string, unknown>;
      calls.push({ method, path: url, body });
      return json({ namespace: 'voice', value: body, version: 1 });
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
