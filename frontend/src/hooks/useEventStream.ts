import { useEffect } from 'react';
import { useQueryClient } from '@tanstack/react-query';

/** Eventos do EventBus que invalidam consultas da fila (F0-T16). */
export const JOB_EVENTS = ['job.updated'] as const;

/** Rajadas de `job.updated` (progresso frequente) viram uma só atualização por janela. */
export const INVALIDATE_DEBOUNCE_MS = 250;

/**
 * Abre `GET /api/v1/events` e invalida as consultas de jobs quando chega `job.updated`, no máximo
 * uma vez por janela de `INVALIDATE_DEBOUNCE_MS`. Sem polling: o EventSource reconecta sozinho,
 * e a conexão fecha ao desmontar ou se o servidor a encerrar de vez (ex.: sessão expirada).
 */
export function useEventStream(url = '/api/v1/events'): void {
  const queryClient = useQueryClient();

  useEffect(() => {
    if (typeof EventSource === 'undefined') return undefined;
    const source = new EventSource(url, { withCredentials: true });
    let timer: ReturnType<typeof setTimeout> | undefined;
    const onJob = () => {
      if (timer !== undefined) return;
      timer = setTimeout(() => {
        timer = undefined;
        void queryClient.invalidateQueries({ queryKey: ['get', '/api/v1/jobs'] });
      }, INVALIDATE_DEBOUNCE_MS);
    };
    const onError = () => {
      // CLOSED (2): o navegador desistiu de reconectar (401, por exemplo); não fica aberto à toa.
      if (source.readyState === 2) source.close();
    };
    for (const name of JOB_EVENTS) source.addEventListener(name, onJob);
    source.addEventListener('error', onError);
    return () => {
      if (timer !== undefined) clearTimeout(timer);
      for (const name of JOB_EVENTS) source.removeEventListener(name, onJob);
      source.removeEventListener('error', onError);
      source.close();
    };
  }, [queryClient, url]);
}
