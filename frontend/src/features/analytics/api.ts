// Consultas do Analytics (F4-T02a). Os tipos vêm do OpenAPI gerado (`pnpm gen:api`).
import { api } from '@/api/client';
import type { InvalidationRule } from '@/hooks/useEventStream';

export const SUMMARY_PATH = '/api/v1/projects/{project_id}/analytics/summary';
export const SERIES_PATH = '/api/v1/projects/{project_id}/analytics/series';
export const PUBLICATIONS_PATH = '/api/v1/projects/{project_id}/analytics/publications';

/** Ao chegar `analytics.updated` (nova coleta), as consultas do Analytics são atualizadas. */
export const ANALYTICS_RULES: readonly InvalidationRule[] = [
  { event: 'analytics.updated', queryKey: ['get', SUMMARY_PATH] },
  { event: 'analytics.updated', queryKey: ['get', SERIES_PATH] },
  { event: 'analytics.updated', queryKey: ['get', PUBLICATIONS_PATH] },
];

export interface AnalyticsPeriod {
  from: string;
  to: string;
}

export type PublicationSort = 'published_at' | 'views' | 'avg_view_pct' | 'ctr';

export function useAnalyticsSummary(projectId: string, period: AnalyticsPeriod) {
  return api.useQuery(
    'get',
    SUMMARY_PATH,
    { params: { path: { project_id: projectId }, query: period } },
    { enabled: projectId !== '' },
  );
}

export function useAnalyticsSeries(projectId: string, period: AnalyticsPeriod) {
  return api.useQuery(
    'get',
    SERIES_PATH,
    {
      params: {
        path: { project_id: projectId },
        query: { ...period, metric: 'views', granularity: 'day' },
      },
    },
    { enabled: projectId !== '' },
  );
}

export function useAnalyticsPublications(
  projectId: string,
  period: AnalyticsPeriod,
  sort: PublicationSort,
  order: 'asc' | 'desc',
) {
  return api.useQuery(
    'get',
    PUBLICATIONS_PATH,
    {
      params: {
        path: { project_id: projectId },
        query: { ...period, sort, order, limit: 50 },
      },
    },
    { enabled: projectId !== '' },
  );
}
