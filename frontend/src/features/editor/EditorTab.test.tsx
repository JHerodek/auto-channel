import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { axe } from 'jest-axe';

import { urlOf } from '@/lib/text';

import { EditorTab } from './EditorTab';

const BASE = '/api/v1/projects/p1/productions/pr1/timeline';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

const DOC = {
  fps: 30,
  clips: [
    { id: 'c1', asset_id: 'a1', scene_id: 's1', start_frame: 0, frame_count: 102, volume: 1 },
    { id: 'c2', asset_id: 'a2', scene_id: 's2', start_frame: 102, frame_count: 111, volume: 1 },
  ],
  texts: [],
  transitions: [],
};

interface Call {
  method: string;
  path: string;
  body: unknown;
}

/** Fake do servidor: devolve o documento e registra cada chamada (sem rede real). */
function stubServer(options: { opStatus?: number; opBody?: unknown } = {}): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : null;
      const method = (request?.method ?? init?.method ?? 'GET').toUpperCase();
      const path = new URL(request?.url ?? urlOf(input), 'http://localhost').pathname;
      if (method !== 'GET') {
        const text = request ? await request.text() : ((init?.body as string | undefined) ?? '');
        const body: unknown = text === '' ? null : (JSON.parse(text) as unknown);
        calls.push({ method, path, body });
      }
      if (path === `${BASE}/media`)
        return json({ clips: [], waveform_asset_id: null, pending: false });
      if (path === BASE && method === 'GET') {
        return json({
          version: 1,
          variant: 'long_16x9',
          document: DOC,
          can_undo: true,
          can_redo: false,
        });
      }
      if (path === `${BASE}/ops` && method === 'POST') {
        if (options.opStatus)
          return json(
            options.opBody ?? {
              code: 'x',
              title: 'Recusado',
              status: options.opStatus,
              detail: 'o clipe zeraria',
            },
            options.opStatus,
          );
        return json({
          version: 2,
          variant: 'long_16x9',
          document: DOC,
          can_undo: true,
          can_redo: false,
        });
      }
      if (method !== 'GET')
        return json({
          version: 2,
          variant: 'long_16x9',
          document: DOC,
          can_undo: true,
          can_redo: false,
        });
      return json({ code: 'test.unexpected', title: path }, 404);
    }),
  );
  return calls;
}

function renderTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <EditorTab projectId="p1" productionId="pr1" />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('EditorTab timeline', () => {
  it('draws one block per clip with width = frames × px/frame, and zoom − halves it', async () => {
    stubServer();
    renderTab();
    const user = userEvent.setup();
    const blocks = await screen.findAllByTestId('clip-block');
    // zoom padrão 2 px/quadro
    expect(blocks[0]).toHaveStyle({ width: '204px' });
    expect(blocks[1]).toHaveStyle({ width: '222px' });

    await user.click(screen.getByRole('button', { name: 'Afastar' }));
    expect(screen.getByTestId('zoom-label')).toHaveTextContent('1 px/quadro');
    expect((await screen.findAllByTestId('clip-block'))[0]).toHaveStyle({ width: '102px' });
    expect((await screen.findAllByTestId('clip-block'))[1]).toHaveStyle({ width: '111px' });
  });

  it('moves the playhead when the ruler is clicked (snapped to a clip border)', async () => {
    stubServer();
    renderTab();
    await screen.findAllByTestId('clip-block');

    // 204 px a 2 px/quadro = quadro 102, que é a borda entre os clipes
    fireEvent.pointerDown(screen.getByTestId('ruler'), { clientX: 204 });

    await waitFor(() => {
      expect(screen.getByRole('slider', { name: 'Cursor' })).toHaveAttribute(
        'aria-valuenow',
        '102',
      );
    });
  });
});

describe('EditorTab operations', () => {
  it('splits the clip under the playhead with the S key', async () => {
    const calls = stubServer();
    renderTab();
    await screen.findAllByTestId('clip-block');
    fireEvent.pointerDown(screen.getByTestId('ruler'), { clientX: 300 }); // quadro 150, no c2
    await waitFor(() => {
      expect(screen.getByRole('slider', { name: 'Cursor' })).toHaveAttribute(
        'aria-valuenow',
        '150',
      );
    });

    fireEvent.keyDown(window, { key: 's' });

    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'POST',
        path: `${BASE}/ops`,
        body: { base_version: 1, op: { op: 'split', clip: 'c2', at_frame: 150 } },
      });
    });
  });

  it('undoes with Ctrl+Z', async () => {
    const calls = stubServer();
    renderTab();
    await screen.findAllByTestId('clip-block');

    fireEvent.keyDown(window, { key: 'z', ctrlKey: true });

    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'POST',
        path: `${BASE}/actions/undo`,
        body: { base_version: 1 },
      });
    });
  });

  it('deletes the selected clip with ripple', async () => {
    const calls = stubServer();
    renderTab();
    const blocks = await screen.findAllByTestId('clip-block');
    fireEvent.click(blocks[0] as HTMLElement);

    fireEvent.keyDown(window, { key: 'Delete' });

    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'POST',
        path: `${BASE}/ops`,
        body: { base_version: 1, op: { op: 'delete', clip: 'c1', ripple: true } },
      });
    });
  });

  it('sends one set_volume when the volume field is committed', async () => {
    const calls = stubServer();
    renderTab();
    const blocks = await screen.findAllByTestId('clip-block');
    fireEvent.click(blocks[1] as HTMLElement);
    const volume = screen.getByLabelText('Volume (0 a 2)');

    fireEvent.change(volume, { target: { value: '0.5' } });
    fireEvent.blur(volume);

    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'POST',
        path: `${BASE}/ops`,
        body: { base_version: 1, op: { op: 'set_volume', clip: 'c2', volume: 0.5 } },
      });
    });
  });

  it('shortcuts do not fire while typing in the text field', async () => {
    const calls = stubServer();
    renderTab();
    await screen.findAllByTestId('clip-block');
    const field = screen.getByLabelText('Texto');
    const user = userEvent.setup();

    await user.click(field);
    await user.type(field, 'sss');

    expect(calls.filter((call) => call.path === `${BASE}/ops`)).toHaveLength(0);
    expect(field).toHaveValue('sss');
  });

  it('shows the server reason when an operation is refused, and sends it only once', async () => {
    const calls = stubServer({ opStatus: 422 });
    renderTab();
    const blocks = await screen.findAllByTestId('clip-block');
    fireEvent.click(blocks[0] as HTMLElement);

    fireEvent.keyDown(window, { key: '[', code: 'BracketLeft' }); // aparar 1 quadro do início

    expect(await screen.findByText('o clipe zeraria', { exact: false })).toBeInTheDocument();
    expect(calls.filter((call) => call.path === `${BASE}/ops`)).toHaveLength(1);
  });
});

describe('EditorTab accessibility', () => {
  it('has no axe violations once the timeline is loaded', async () => {
    stubServer();
    const { container } = renderTab();
    await screen.findAllByTestId('clip-block');

    expect(await axe(container)).toHaveNoViolations();
  });
});
