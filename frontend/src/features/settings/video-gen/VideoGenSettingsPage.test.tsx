import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { VideoGenSettingsPage } from './VideoGenSettingsPage';

const CHECK = '/api/v1/settings/video_gen/actions/test-comfyui';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <VideoGenSettingsPage />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('VideoGenSettingsPage', () => {
  it('shows the GPU and a low-VRAM warning as text, without blocking', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const request = input instanceof Request ? input : null;
        const path = new URL(request?.url ?? urlOf(input), 'http://localhost').pathname;
        if (path === CHECK) {
          return json({
            reachable: true,
            version: '0.3.10',
            devices: [{ name: 'NVIDIA RTX 3060', vram_total_mb: 6144, vram_free_mb: 5120 }],
            workflow_ok: true,
            warnings: ['low_vram'],
            hint: null,
          });
        }
        return json({ code: 'test.unexpected', title: path }, 404);
      }),
    );
    renderPage();
    const user = userEvent.setup();

    await user.click(screen.getByRole('button', { name: 'Testar conexão' }));

    expect(await screen.findByText(/NVIDIA RTX 3060/)).toBeInTheDocument();
    expect(screen.getByText(/VRAM abaixo de 8 GB/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Testar conexão' })).toBeEnabled();
  });

  it('explains how to fix an unreachable ComfyUI', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const request = input instanceof Request ? input : null;
        const path = new URL(request?.url ?? urlOf(input), 'http://localhost').pathname;
        if (path === CHECK) {
          return json({
            reachable: false,
            version: null,
            devices: [],
            workflow_ok: true,
            warnings: [],
            hint: 'Abra o ComfyUI e confira a URL.',
          });
        }
        return json({ code: 'test.unexpected', title: path }, 404);
      }),
    );
    renderPage();
    const user = userEvent.setup();

    await user.click(screen.getByRole('button', { name: 'Testar conexão' }));

    await waitFor(() => {
      expect(screen.getByText(/Abra o ComfyUI e confira a URL/)).toBeInTheDocument();
    });
  });
});
