import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderHook, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { peaksOf, useWaveform } from './useWaveform';

afterEach(() => {
  vi.unstubAllGlobals();
});

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

describe('peaksOf', () => {
  it('lê os picos numéricos e descarta valores de outro tipo', () => {
    expect(peaksOf({ peaks: [0, 128, 'x', 255, null] })).toEqual([0, 128, 255]);
  });

  it('formato inválido vira null', () => {
    expect(peaksOf(null)).toBeNull();
    expect(peaksOf('texto')).toBeNull();
    expect(peaksOf({})).toBeNull();
    expect(peaksOf({ peaks: 'não é lista' })).toBeNull();
  });
});

describe('useWaveform', () => {
  it('busca o JSON do asset do projeto e devolve os picos', async () => {
    const fetchMock = vi.fn(() =>
      Promise.resolve(new Response(JSON.stringify({ peaks: [1, 2, 3] }), { status: 200 })),
    );
    vi.stubGlobal('fetch', fetchMock);

    const { result } = renderHook(() => useWaveform('p1', 'a1'), { wrapper });

    await waitFor(() => {
      expect(result.current.data).toEqual([1, 2, 3]);
    });
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/projects/p1/assets/a1/content', {
      credentials: 'include',
    });
  });

  it('resposta com erro vira estado de erro', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve(new Response('{}', { status: 404 }))),
    );

    const { result } = renderHook(() => useWaveform('p1', 'a1'), { wrapper });

    await waitFor(() => {
      expect(result.current.isError).toBe(true);
    });
  });

  it('sem asset (ou sem projeto) não faz requisição', () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);

    renderHook(() => useWaveform('p1', null), { wrapper });
    renderHook(() => useWaveform('', 'a1'), { wrapper });

    expect(fetchMock).not.toHaveBeenCalled();
  });
});
