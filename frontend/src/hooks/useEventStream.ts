import { useEffect } from 'react';
import { useQueryClient } from '@tanstack/react-query';

/** Eventos do EventBus que invalidam consultas da fila (F0-T16). */
export const JOB_EVENTS = ['job.updated'] as const;

/**
 * Abre `GET /api/v1/events` e, a cada `job.updated`, invalida as consultas de jobs.
 * Sem polling: o EventSource reconecta sozinho e fecha ao desmontar.
 */
export function useEventStream(url = '/api/v1/events'): void {
  const queryClient = useQueryClient();

  useEffect(() => {
    if (typeof EventSource === 'undefined') return undefined;
    const source = new EventSource(url, { withCredentials: true });
    const onJob = () => {
      void queryClient.invalidateQueries({ queryKey: ['get', '/api/v1/jobs'] });
    };
    for (const name of JOB_EVENTS) source.addEventListener(name, onJob);
    return () => {
      for (const name of JOB_EVENTS) source.removeEventListener(name, onJob);
      source.close();
    };
  }, [queryClient, url]);
}
