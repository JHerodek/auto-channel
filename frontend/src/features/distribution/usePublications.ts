// Lista paginada de publicações (F5-T24): segue `next_cursor` até o fim, com o filtro na chave.
import { useInfiniteQuery } from '@tanstack/react-query';

import { fetchClient } from '@/api/client';
import { ProblemError, throwIfProblem } from '@/lib/problem';

import {
  PUBLICATIONS_PATH,
  publicationsKey,
  type Platform,
  type PublicationStatus,
} from './shared';

export const PAGE_SIZE = 50;

export function usePublications(
  projectId: string,
  platform: Platform | '',
  status: PublicationStatus | '',
) {
  const query: { limit: number; platform?: Platform; status?: PublicationStatus } = {
    limit: PAGE_SIZE,
  };
  if (platform) query.platform = platform;
  if (status) query.status = status;
  // Mesmo formato de chave do cliente gerado: a invalidação por projeto continua casando.
  const [method, path, init] = publicationsKey(projectId);
  return useInfiniteQuery({
    queryKey: [method, path, { params: { ...init.params, query } }],
    initialPageParam: null as string | null,
    queryFn: async ({ pageParam, signal }) => {
      const { data, error } = await fetchClient.GET(PUBLICATIONS_PATH, {
        params: {
          path: { project_id: projectId },
          // O primeiro pedido não leva cursor (o backend rejeita cursor vazio).
          query: pageParam ? { ...query, cursor: pageParam } : query,
        },
        signal,
      });
      throwIfProblem(error);
      if (!data) throw new ProblemError(null);
      return data;
    },
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
}
