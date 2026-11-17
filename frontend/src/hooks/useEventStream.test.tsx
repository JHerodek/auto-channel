import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ReactNode } from 'react';

import { INVALIDATE_DEBOUNCE_MS, useEventStream } from '@/hooks/useEventStream';

class FakeEventSource {
  static instances: FakeEventSource[] = [];
  listeners = new Map<string, () => void>();
  closed = false;
  readyState = 1;
  constructor(public url: string) {
    FakeEventSource.instances.push(this);
  }
  addEventListener(name: string, fn: () => void) {
    this.listeners.set(name, fn);
  }
  removeEventListener(name: string) {
    this.listeners.delete(name);
  }
  close() {
    this.closed = true;
  }
  emit(name: string) {
    this.listeners.get(name)?.();
  }
}

function setup() {
  const client = new QueryClient();
  const spy = vi.spyOn(client, 'invalidateQueries').mockResolvedValue(undefined);
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  const hook = renderHook(
    () => {
      useEventStream();
    },
    { wrapper },
  );
  const source = FakeEventSource.instances[0];
  if (!source) throw new Error('EventSource não aberto');
  return { spy, source, hook };
}

describe('useEventStream', () => {
  beforeEach(() => {
    FakeEventSource.instances = [];
    vi.stubGlobal('EventSource', FakeEventSource);
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('invalida as consultas de jobs quando chega job.updated', () => {
    const { spy, source } = setup();

    source.emit('job.updated');
    expect(spy).not.toHaveBeenCalled(); // espera a janela, para agrupar a rajada
    act(() => {
      vi.advanceTimersByTime(INVALIDATE_DEBOUNCE_MS);
    });

    expect(spy).toHaveBeenCalledWith({ queryKey: ['get', '/api/v1/jobs'] });
  });

  it('uma rajada de eventos vira uma só atualização', () => {
    const { spy, source } = setup();

    for (let index = 0; index < 20; index += 1) source.emit('job.updated');
    act(() => {
      vi.advanceTimersByTime(INVALIDATE_DEBOUNCE_MS);
    });

    expect(spy).toHaveBeenCalledTimes(1);
  });

  it('fecha a conexão ao desmontar e cancela a atualização pendente', () => {
    const { spy, source, hook } = setup();
    source.emit('job.updated');

    hook.unmount();
    act(() => {
      vi.advanceTimersByTime(INVALIDATE_DEBOUNCE_MS * 2);
    });

    expect(source.closed).toBe(true);
    expect(spy).not.toHaveBeenCalled();
  });

  it('fecha a conexão se o navegador desistir de reconectar', () => {
    const { source } = setup();

    source.readyState = 2; // CLOSED, por exemplo depois de um 401
    source.emit('error');

    expect(source.closed).toBe(true);
  });
});
