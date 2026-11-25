import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import type { SceneRow as SceneData } from './api';
import { SceneVideoControls } from './SceneVideoControls';

const SCENE: SceneData = {
  id: 's1',
  position: 0,
  visual_query_en: 'sleeping child',
  caption_text: 'Durma bem',
  locked: false,
  asset_override_id: null,
  content_hash: 'h1',
  visual_source: 'ai_video',
  video_prompt: 'A calm bedroom',
  video_gen_provider: 'veo',
  target_duration_s: 8,
};

const SCENE_PATH = '/api/v1/projects/p1/productions/pr1/scenes/s1';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

const ESTIMATE = {
  provider: 'veo',
  cost_usd: 0.25,
  seconds: 5,
  month_spent_usd: 1,
  month_cap_usd: 5,
  would_exceed: false,
  needs_confirmation: true,
};

function stubApi(estimate: Record<string, unknown> = ESTIMATE) {
  const calls: { method: string; path: string; body: unknown }[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : null;
      const method = (request?.method ?? init?.method ?? 'GET').toUpperCase();
      const path = new URL(request?.url ?? urlOf(input), 'http://localhost').pathname;
      if (path === `${SCENE_PATH}/actions/estimate-video`) {
        calls.push({ method, path, body: null });
        return json(estimate);
      }
      if (method !== 'GET') {
        const text = request ? await request.text() : ((init?.body as string | undefined) ?? '');
        calls.push({ method, path, body: text === '' ? null : (JSON.parse(text) as unknown) });
        return json({ ...SCENE }, 200);
      }
      return json({ code: 'test.unexpected', title: path }, 404);
    }),
  );
  return calls;
}

function renderControls(scene: SceneData = SCENE) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <SceneVideoControls projectId="p1" productionId="pr1" scene={scene} />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('SceneVideoControls', () => {
  it('changes the visual origin with a PATCH', async () => {
    const calls = stubApi();
    renderControls({ ...SCENE, visual_source: 'stock' });
    const user = userEvent.setup();

    await user.selectOptions(await screen.findByLabelText('Origem do visual'), 'ai_video');

    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'PATCH',
        path: SCENE_PATH,
        body: { visual_source: 'ai_video' },
      });
    });
  });

  it('marks AI video as synthetic content', async () => {
    stubApi();
    renderControls();

    expect(await screen.findByText('Conteúdo sintético (IA)')).toBeInTheDocument();
  });

  it('asks for confirmation with the estimated cost before generating', async () => {
    const calls = stubApi();
    renderControls();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Gerar com IA' }));

    // o custo vem do servidor (estimate-video), nunca de uma conta no cliente
    expect(await screen.findByText(/US\$ 0,25/)).toBeInTheDocument();
    expect(screen.getByText(/Gasto do mês: US\$ 1,00 de US\$ 5,00/)).toBeInTheDocument();
    expect(calls.some((call) => call.path.endsWith('/actions/estimate-video'))).toBe(true);
    expect(calls.some((call) => call.path.endsWith('/actions/generate-video'))).toBe(false);

    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Gerar com IA' }));
    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'POST',
        path: `${SCENE_PATH}/actions/generate-video`,
        body: { confirm: true, confirmed_cost_usd: 0.25 },
      });
    });
  });

  it('warns when the server says the clip would exceed the monthly cap', async () => {
    stubApi({ ...ESTIMATE, would_exceed: true });
    renderControls();

    await userEvent.setup().click(await screen.findByRole('button', { name: 'Gerar com IA' }));

    expect(await screen.findByText(/passaria do teto mensal/)).toBeInTheDocument();
  });

  it('asks the server for a scene without a provider instead of assuming it is free', async () => {
    const calls = stubApi({ ...ESTIMATE, provider: 'comfyui', cost_usd: 0 });
    renderControls({ ...SCENE, video_gen_provider: null });

    await userEvent.setup().click(await screen.findByRole('button', { name: 'Gerar com IA' }));

    expect(await screen.findByText(/US\$ 0,00/)).toBeInTheDocument();
    expect(calls.some((call) => call.path.endsWith('/actions/estimate-video'))).toBe(true);
  });
});
