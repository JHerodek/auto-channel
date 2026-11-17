import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ReactNode } from 'react';

import { useEventStream } from '@/hooks/useEventStream';

class FakeEventSource {
  static instances: FakeEventSource[] = [];
  listeners = new Map<string, () => void>();
  closed = false;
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

describe('useEventStream', () => {
  beforeEach(() => {
    FakeEventSource.instances = [];
    vi.stubGlobal('EventSource', FakeEventSource);
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('invalida as consultas de jobs quando chega job.updated', () => {
    const client = new QueryClient();
    const spy = vi.spyOn(client, 'invalidateQueries').mockResolvedValue(undefined);
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );

    renderHook(
      () => {
        useEventStream();
      },
      { wrapper },
    );
    const source = FakeEventSource.instances[0];
    if (!source) throw new Error('EventSource não aberto');
    source.emit('job.updated');

    expect(spy).toHaveBeenCalledWith({ queryKey: ['get', '/api/v1/jobs'] });
  });

  it('fecha a conexão ao desmontar', () => {
    const client = new QueryClient();
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
    const { unmount } = renderHook(
      () => {
        useEventStream();
      },
      { wrapper },
    );

    unmount();

    const source = FakeEventSource.instances[0];
    expect(source?.closed).toBe(true);
  });
});
