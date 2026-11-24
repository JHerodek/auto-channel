// Regras SSE da Visão Geral: o que vira item no feed de atividade e o que invalida a consulta.
import { t } from '@/lib/i18n';
import type { InvalidationRule } from '@/hooks/useEventStream';

/** Chave da consulta `GET /api/v1/overview` no TanStack Query (gerada pelo openapi-react-query). */
export const OVERVIEW_QUERY_KEY = ['get', '/api/v1/overview'] as const;

/** Item do feed de atividade, antes de receber id. */
export interface ActivityDraft {
  at: Date;
  text: string;
  tone: 'ok' | 'error';
}

/** Textos de cada estado final de job (pt-BR, no catálogo). */
const FINAL_STATUS_TEXT: Record<string, { key: string; tone: ActivityDraft['tone'] }> = {
  succeeded: { key: 'overview.activity.succeeded', tone: 'ok' },
  failed: { key: 'overview.activity.failed', tone: 'error' },
  dead: { key: 'overview.activity.dead', tone: 'error' },
};

/**
 * Transforma o payload de `job.updated` em item do feed. Só estados finais entram: progresso e
 * "leased" são ruído para a visão geral. Devolve `null` para qualquer outro payload.
 */
export function activityFromJob(data: unknown): ActivityDraft | null {
  if (typeof data !== 'object' || data === null) return null;
  const status = (data as { status?: unknown }).status;
  const type = (data as { type?: unknown }).type;
  if (typeof status !== 'string' || typeof type !== 'string') return null;
  const final = FINAL_STATUS_TEXT[status];
  if (!final) return null;
  return { at: new Date(), text: `${t(final.key)}: ${type}`, tone: final.tone };
}

/** Eventos que mudam cota, disco ou métricas: refazem a Visão Geral (sem polling). */
const REFRESH_EVENTS = ['quota.exhausted', 'storage.alert', 'analytics.updated'] as const;

/**
 * Regras da Visão Geral. `job.updated` alimenta o feed e refaz a consulta (alertas como
 * `job_dead` dependem dela). `onActivity` é chamado na hora, sem debounce.
 */
export function overviewRules(onActivity: (item: ActivityDraft) => void): InvalidationRule[] {
  return [
    {
      event: 'job.updated',
      queryKey: OVERVIEW_QUERY_KEY,
      onMessage: (data) => {
        const item = activityFromJob(data);
        if (item) onActivity(item);
      },
    },
    ...REFRESH_EVENTS.map((event) => ({ event, queryKey: OVERVIEW_QUERY_KEY })),
  ];
}
