import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/components/Toaster';
import { urlOf } from '@/lib/text';

import type { SceneRow as SceneData } from './api';
import { SceneRow } from './SceneRow';

const SCENE: SceneData = {
  id: 's1',
  position: 0,
  visual_query_en: 'sleeping child',
  caption_text: 'Durma bem',
  locked: false,
  asset_override_id: null,
  content_hash: 'h1',
  visual_source: 'stock',
  video_prompt: '',
  video_gen_provider: null,
  target_duration_s: 4,
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function row(scene: SceneData, onEdited: () => void) {
  return (
    <SceneRow
      projectId="p1"
      productionId="pr1"
      scene={scene}
      section="hook"
      narration="Durma bem todas as noites"
      onEdited={onEdited}
    />
  );
}

function renderRow(scene: SceneData = SCENE, onEdited = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const { rerender } = render(
    <QueryClientProvider client={client}>
      <ToastProvider>{row(scene, onEdited)}</ToastProvider>
    </QueryClientProvider>,
  );
  const rerenderWith = (next: SceneData) => {
    rerender(
      <QueryClientProvider client={client}>
        <ToastProvider>{row(next, onEdited)}</ToastProvider>
      </QueryClientProvider>,
    );
  };
  return { onEdited, rerenderWith };
}

/** fetch falso: registra PATCH e responde conforme `patchStatus`. */
function stubPatch(patchStatus: number) {
  const patches: unknown[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : null;
      const method = (request?.method ?? init?.method ?? 'GET').toUpperCase();
      if (method === 'PATCH') {
        const text = request
          ? await request.text()
          : typeof init?.body === 'string'
            ? init.body
            : '{}';
        patches.push(JSON.parse(text));
        return patchStatus === 200
          ? json({ ...SCENE, visual_query_en: 'calm sea' })
          : json({ code: 'scene.error', title: 'Falhou', status: patchStatus }, patchStatus);
      }
      return json({ code: 'test.unexpected', title: urlOf(input) }, 404);
    }),
  );
  return patches;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('SceneRow', () => {
  it('saves the search term and caption and tells the parent', async () => {
    const patches = stubPatch(200);
    const { onEdited } = renderRow();
    const user = userEvent.setup();

    const term = screen.getByLabelText('Termo de busca (inglês)');
    await user.clear(term);
    await user.type(term, 'calm sea');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => {
      expect(onEdited).toHaveBeenCalledWith('s1');
    });
    expect(patches).toEqual([{ visual_query_en: 'calm sea', caption_text: 'Durma bem' }]);
  });

  it('toggles the lock with aria-pressed and sends locked true', async () => {
    const patches = stubPatch(200);
    renderRow();
    const user = userEvent.setup();

    const lock = screen.getByRole('button', { name: 'Livre' });
    expect(lock).toHaveAttribute('aria-pressed', 'false');
    await user.click(lock);

    await waitFor(() => {
      expect(patches).toEqual([{ locked: true }]);
    });
  });

  it('shows an alert when saving fails', async () => {
    stubPatch(422);
    renderRow();
    const user = userEvent.setup();

    await user.click(screen.getByRole('button', { name: 'Salvar' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Não foi possível salvar a alteração.',
    );
  });

  it('marks a scene that already has its own clip', () => {
    stubPatch(200);
    renderRow({ ...SCENE, asset_override_id: 'a1' });

    expect(screen.getByText('Clipe próprio')).toBeInTheDocument();
  });

  it('opens the candidate picker and the own-clip upload on demand', async () => {
    stubPatch(200);
    renderRow();
    const user = userEvent.setup();

    const again = screen.getByRole('button', { name: 'Buscar de novo' });
    expect(again).toHaveAttribute('aria-expanded', 'false');
    await user.click(again);
    expect(screen.getByRole('region', { name: 'Escolher clipe' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Enviar clipe próprio' }));
    expect(screen.getByRole('heading', { name: 'Clipe próprio' })).toBeInTheDocument();
  });

  it('does not count a lock toggle as an edit to re-render', async () => {
    stubPatch(200);
    const { onEdited } = renderRow();
    const user = userEvent.setup();

    await user.click(screen.getByRole('button', { name: 'Livre' }));

    expect(await screen.findByRole('status', { name: '' })).toHaveTextContent(
      'Alteração da cena salva.',
    );
    expect(onEdited).not.toHaveBeenCalled();
  });

  it('does not count saving unchanged text as an edit', async () => {
    stubPatch(200);
    const { onEdited } = renderRow();
    const user = userEvent.setup();

    await user.click(screen.getByRole('button', { name: 'Salvar' }));

    await screen.findByText('Alteração da cena salva.');
    expect(onEdited).not.toHaveBeenCalled();
  });

  it('follows the server when the term and caption change after swapping the clip', () => {
    stubPatch(200);
    const { rerenderWith } = renderRow();
    expect(screen.getByLabelText('Termo de busca (inglês)')).toHaveValue('sleeping child');

    rerenderWith({ ...SCENE, visual_query_en: 'calm sea', caption_text: 'Mar calmo' });

    expect(screen.getByLabelText('Termo de busca (inglês)')).toHaveValue('calm sea');
    expect(screen.getByLabelText('Legenda')).toHaveValue('Mar calmo');
  });
});
