import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { VoiceTab } from './VoiceTab';

const STORYBOARD = '/api/v1/projects/p1/productions/pr1/storyboard';
const REGENERATE = '/api/v1/projects/p1/productions/pr1/voice/actions/regenerate';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function scene(position: number, audioUrl: string | null) {
  return {
    scene_id: `s${String(position)}`,
    position,
    section: 'body',
    caption_text: '',
    poster_url: null,
    audio_url: audioUrl,
    audio_duration_s: 4,
    clip_url: null,
    attribution: null,
  };
}

function stubApi(scenes: unknown[], regenerateStatus: number) {
  const posts: string[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : null;
      const method = (request?.method ?? init?.method ?? 'GET').toUpperCase();
      const path = new URL(request?.url ?? urlOf(input), 'http://localhost').pathname;
      if (path === STORYBOARD) return json(scenes);
      if (path === REGENERATE && method === 'POST') {
        posts.push(path);
        return regenerateStatus === 202
          ? json({ job_id: 'j1' }, 202)
          : json(
              { code: 'voice.failed', title: 'Falhou', status: regenerateStatus },
              regenerateStatus,
            );
      }
      return json({ code: 'test.unexpected', title: path }, 404);
    }),
  );
  return posts;
}

function renderTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <VoiceTab projectId="p1" productionId="pr1" />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('VoiceTab', () => {
  it('lists only the scenes that have narration audio', async () => {
    stubApi([scene(0, '/audio/0.mp3'), scene(1, null), scene(2, '/audio/2.mp3')], 202);
    const { container } = renderTab();

    expect(await screen.findByText('Cena 1')).toBeInTheDocument();
    expect(screen.getByText('Cena 3')).toBeInTheDocument();
    expect(screen.queryByText('Cena 2')).not.toBeInTheDocument();
    expect(container.querySelectorAll('audio')).toHaveLength(2);
  });

  it('shows the empty state when no scene has audio', async () => {
    stubApi([scene(0, null)], 202);
    renderTab();

    expect(await screen.findByText('Ainda não há narração.')).toBeInTheDocument();
  });

  it('queues a regeneration and confirms it', async () => {
    const posts = stubApi([], 202);
    renderTab();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: /regenerar/i }));

    await waitFor(() => {
      expect(posts).toHaveLength(1);
    });
    expect(await screen.findByRole('status')).toBeInTheDocument();
  });

  it('shows an alert when the regeneration fails', async () => {
    stubApi([], 409);
    renderTab();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: /regenerar/i }));

    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });
});
