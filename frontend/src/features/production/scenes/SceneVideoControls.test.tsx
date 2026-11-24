import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import type { SceneRow as SceneData } from './api';
import { estimateVideoCost, SceneVideoControls } from './SceneVideoControls';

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

const SETTINGS = '/api/v1/projects/p1/settings/video_gen';
const SCENE_PATH = '/api/v1/projects/p1/productions/pr1/scenes/s1';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function stubApi() {
  const calls: { method: string; path: string; body: unknown }[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : null;
      const method = (request?.method ?? init?.method ?? 'GET').toUpperCase();
      const path = new URL(request?.url ?? urlOf(input), 'http://localhost').pathname;
      if (method !== 'GET') {
        const text = request ? await request.text() : ((init?.body as string | undefined) ?? '');
        calls.push({ method, path, body: text === '' ? null : (JSON.parse(text) as unknown) });
        return json({ ...SCENE }, 200);
      }
      if (path === SETTINGS) {
        return json({
          namespace: 'video_gen',
          values: { price_per_second_usd: 0.05, clip_seconds: 5, veo: { clip_seconds: 5 } },
          origins: {},
        });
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

describe('estimateVideoCost', () => {
  const values = { price_per_second_usd: 0.05, clip_seconds: 5, veo: { clip_seconds: 5 } };

  it('charges the short Veo clip length, not the whole scene', () => {
    expect(estimateVideoCost(values, 'veo', 8)).toBe(0.25);
  });

  it('is free for ComfyUI (local GPU) and unknown without settings', () => {
    expect(estimateVideoCost(values, 'comfyui', 8)).toBe(0);
    expect(estimateVideoCost(undefined, 'veo', 8)).toBeNull();
  });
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

    expect(await screen.findByText(/US\$ 0,25/)).toBeInTheDocument();
    expect(calls.some((call) => call.path.endsWith('/actions/generate-video'))).toBe(false);

    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Gerar com IA' }));
    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'POST',
        path: `${SCENE_PATH}/actions/generate-video`,
        body: { confirm: true },
      });
    });
  });
});
