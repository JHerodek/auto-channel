import { useEffect } from 'react';
import { useQueryClient } from '@tanstack/react-query';

/** Eventos do EventBus que invalidam consultas da fila (F0-T16). */
export const JOB_EVENTS = ['job.updated'] as const;

/** Rajadas de um mesmo evento (progresso frequente) viram uma só atualização por janela. */
export const INVALIDATE_DEBOUNCE_MS = 250;

/**
 * Evento do EventBus que invalida uma consulta do TanStack Query. `onMessage`, se houver, recebe o
 * payload JSON de cada evento na hora (sem a janela de debounce), para telas que mostram atividade.
 */
export interface InvalidationRule {
  event: string;
  queryKey: readonly unknown[];
  onMessage?: (data: unknown) => void;
}

/** Lê o `data` (JSON) de um evento SSE; devolve `undefined` se não for JSON válido. */
function readEventData(event: Event | undefined): unknown {
  const raw: unknown = (event as MessageEvent<unknown> | undefined)?.data;
  if (typeof raw !== 'string') return undefined;
  try {
    return JSON.parse(raw) as unknown;
  } catch {
    return undefined;
  }
}

export const JOB_RULE: InvalidationRule = {
  event: 'job.updated',
  queryKey: ['get', '/api/v1/jobs'],
};

/**
 * Abre `GET /api/v1/events` e invalida as consultas de cada regra quando o evento chega, no máximo
 * uma vez por janela de `INVALIDATE_DEBOUNCE_MS` por regra. Sem polling: o EventSource reconecta
 * sozinho, e a conexão fecha ao desmontar ou se o servidor a encerrar de vez (ex.: sessão expirada).
 */
export function useEventStream(
  url = '/api/v1/events',
  rules: readonly InvalidationRule[] = [JOB_RULE],
): void {
  const queryClient = useQueryClient();

  useEffect(() => {
    if (typeof EventSource === 'undefined') return undefined;
    const source = new EventSource(url, { withCredentials: true });
    const timers = new Map<InvalidationRule, ReturnType<typeof setTimeout>>();
    const listeners = rules.map((rule) => {
      const onEvent = (event: Event) => {
        rule.onMessage?.(readEventData(event));
        if (timers.has(rule)) return;
        timers.set(
          rule,
          setTimeout(() => {
            timers.delete(rule);
            void queryClient.invalidateQueries({ queryKey: [...rule.queryKey] });
          }, INVALIDATE_DEBOUNCE_MS),
        );
      };
      source.addEventListener(rule.event, onEvent);
      return { event: rule.event, onEvent };
    });
    const onError = () => {
      // CLOSED (2): o navegador desistiu de reconectar (401, por exemplo); não fica aberto à toa.
      if (source.readyState === 2) source.close();
    };
    source.addEventListener('error', onError);
    return () => {
      for (const timer of timers.values()) clearTimeout(timer);
      for (const { event, onEvent } of listeners) source.removeEventListener(event, onEvent);
      source.removeEventListener('error', onError);
      source.close();
    };
  }, [queryClient, url, rules]);
}
