import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { axe } from 'jest-axe';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { FirstVideoChecklist } from './FirstVideoChecklist';

const ITEMS = [
  { key: 'gemini_key', done: true },
  { key: 'project_created', done: true },
  { key: 'idea_approved', done: false },
  { key: 'script_approved', done: false },
  { key: 'video_ready', done: false },
  { key: 'exported_or_scheduled', done: false },
];

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  });
}

function stubChecklist(items: typeof ITEMS): void {
  const done = items.filter((item) => item.done).length;
  const next = items.find((item) => !item.done)?.key ?? null;
  vi.stubGlobal('fetch', (input: RequestInfo | URL) => {
    const path = new URL(urlOf(input), 'http://localhost').pathname;
    if (path === '/api/v1/onboarding/checklist') {
      return Promise.resolve(
        json({ items, done_count: done, total: items.length, next_key: next }),
      );
    }
    return Promise.resolve(json({ code: 'not_found' }));
  });
}

function renderCard(slug = 'canal-sono') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <FirstVideoChecklist slug={slug} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('cartão Primeiro vídeo', () => {
  it('mostra os seis itens com texto e o progresso', async () => {
    stubChecklist(ITEMS);
    renderCard();

    expect(await screen.findByText('Primeiro vídeo · 2/6')).toBeInTheDocument();
    expect(screen.getByText('Chave do Gemini cadastrada')).toBeInTheDocument();
    expect(screen.getByText('Vídeo exportado ou agendado')).toBeInTheDocument();
    expect(screen.getAllByText('pendente')).toHaveLength(4);
  });

  it('destaca o próximo passo com link para a tela certa', async () => {
    stubChecklist(ITEMS);
    renderCard('canal-sono');

    const next = await screen.findByRole('link', { name: 'Próximo passo' });
    expect(next).toHaveAttribute('href', '/p/canal-sono/ideas');
  });

  it('some quando completo, e pode ser reaberto', async () => {
    const user = userEvent.setup();
    stubChecklist(ITEMS.map((item) => ({ ...item, done: true })));
    renderCard();

    await user.click(await screen.findByRole('button', { name: 'Ocultar checklist' }));
    expect(screen.queryByText('Primeiro vídeo · 6/6')).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Mostrar checklist' }));
    expect(await screen.findByText('Primeiro vídeo · 6/6')).toBeInTheDocument();
  });

  it('não tem violações de acessibilidade', async () => {
    stubChecklist(ITEMS);
    const { container } = renderCard();
    await screen.findByText('Primeiro vídeo · 2/6');

    expect(await axe(container)).toHaveNoViolations();
  });
});
