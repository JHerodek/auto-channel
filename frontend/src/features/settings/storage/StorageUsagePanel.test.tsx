import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { formatBytes } from '@/lib/format';

import { StorageUsagePanel } from './StorageUsagePanel';

const USAGE = {
  total_bytes: 900 * 1024,
  quota_bytes: 1024 * 1024,
  percent: 87.9,
  state: 'alert',
  by_project: [{ project_id: 'p1', name: 'Canal', bytes: 900 * 1024 }],
  by_kind: { segment: 900 * 1024 },
};

interface Call {
  method: string;
  path: string;
  dryRun: string | null;
}

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  });
}

function stubStorage(calls: Call[]): void {
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(urlOf(input), 'http://localhost');
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    calls.push({ method, path: url.pathname, dryRun: url.searchParams.get('dry_run') });
    if (url.pathname === '/api/v1/storage/usage') return Promise.resolve(json(USAGE));
    if (url.pathname === '/api/v1/storage/actions/clean-cache') {
      const dryRun = url.searchParams.get('dry_run') === 'true';
      return Promise.resolve(json({ dry_run: dryRun, deleted: 2, bytes: 512 * 1024, reasons: {} }));
    }
    return Promise.resolve(new Response('{}', { status: 404 }));
  });
}

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <StorageUsagePanel />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('StorageUsagePanel', () => {
  it('shows the quota bar with the state in words and the size per project', async () => {
    stubStorage([]);
    renderPanel();

    const bar = await screen.findByRole('progressbar', { name: 'Uso da cota de disco' });
    expect(bar).toHaveAttribute('aria-valuenow', '88');
    expect(screen.getByText('Quase cheio (acima de 80%)')).toBeInTheDocument();
    expect(screen.getByText('Canal')).toBeInTheDocument();
  });

  it('previews the cache cleanup, asks for confirmation, then cleans', async () => {
    const calls: Call[] = [];
    stubStorage(calls);
    renderPanel();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Limpar cache de mídia' }));
    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveTextContent('2 · 512,0 KB');
    expect(calls.some((call) => call.path.endsWith('clean-cache') && call.dryRun === 'true')).toBe(
      true,
    );

    await user.click(screen.getByRole('button', { name: 'Limpar' }));

    await waitFor(() => {
      expect(
        calls.some((call) => call.path.endsWith('clean-cache') && call.dryRun === 'false'),
      ).toBe(true);
    });
    expect(await screen.findByRole('status')).toHaveTextContent('Espaço liberado: 512,0 KB');
  });

  it('formats bytes in Brazilian Portuguese units', () => {
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(1536)).toBe('1,5 KB');
    expect(formatBytes(20 * 1024 ** 3)).toBe('20,0 GB');
  });
});
