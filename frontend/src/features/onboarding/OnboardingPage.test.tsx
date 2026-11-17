import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import OnboardingPage from '@/features/onboarding/OnboardingPage';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function setup(completed: boolean, calls: { method: string; url: string; body: string }[] = []) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : null;
      const url = new URL(urlOf(input), 'http://localhost');
      const method = (request ? request.method : (init?.method ?? 'GET')).toUpperCase();
      const body = request
        ? await request.clone().text()
        : typeof init?.body === 'string'
          ? init.body
          : '';
      calls.push({ method, url: url.pathname, body });
      if (url.pathname === '/api/v1/system/onboarding') {
        return json({ has_gemini_key: completed, project_count: completed ? 1 : 0, completed });
      }
      if (url.pathname === '/api/v1/credentials' && method === 'POST') {
        return json({ id: 'c1', provider: 'gemini', last4: '0000' }, 201);
      }
      if (url.pathname.startsWith('/api/v1/settings/'))
        return json({ namespace: 'voice', value: {}, version: 1 });
      return json({ code: 'not_found' }, 404);
    }),
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/onboarding']}>
        <OnboardingPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/** O campo da chave é o único `type=password` do passo 1 (o título também se chama "Chave do Gemini"). */
async function passwordInput(): Promise<HTMLElement> {
  await screen.findByRole('heading', { name: 'Chave do Gemini' });
  const input = document.querySelector<HTMLElement>('input[type="password"]');
  if (!input) throw new Error('campo de chave não encontrado');
  return input;
}

describe('OnboardingPage', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'EventSource',
      class {
        addEventListener() {}
        removeEventListener() {}
        close() {}
      },
    );
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('com onboarding pendente mostra o passo 1 (chave do Gemini)', async () => {
    setup(false);

    expect(await screen.findByRole('heading', { name: 'Chave do Gemini' })).toBeInTheDocument();
  });

  it('salvar a chave envia POST de credencial e mostra só o last4', async () => {
    const calls: { method: string; url: string; body: string }[] = [];
    setup(false, calls);

    fireEvent.change(await passwordInput(), { target: { value: 'k-0000' } });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));

    expect(await screen.findByText('••••0000')).toBeInTheDocument();
    const post = calls.find((c) => c.method === 'POST' && c.url === '/api/v1/credentials');
    expect(JSON.parse(post?.body ?? '{}')).toMatchObject({ provider: 'gemini', kind: 'api_key' });
    expect(document.body.innerHTML).not.toContain('k-0000');
  });

  it('escolher o Piper envia PUT de voz com provider piper', async () => {
    const calls: { method: string; url: string; body: string }[] = [];
    setup(false, calls);
    fireEvent.change(await passwordInput(), { target: { value: 'k-0000' } });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    await screen.findByText('••••0000');
    fireEvent.click(screen.getByRole('button', { name: 'Continuar' }));

    fireEvent.click(await screen.findByRole('radio', { name: /Piper/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Continuar' }));

    await waitFor(() => {
      const put = calls.find((c) => c.method === 'PUT' && c.url === '/api/v1/settings/voice');
      expect(JSON.parse(put?.body ?? '{}')).toEqual({ provider: 'piper' });
    });
  });

  it('com onboarding concluído sai do assistente', async () => {
    setup(true);
    await waitFor(() => {
      expect(screen.queryByRole('heading', { name: 'Chave do Gemini' })).toBeNull();
    });
  });
});
