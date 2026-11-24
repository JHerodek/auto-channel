// Dados do heatmap e das sugestões de horário (F4-T05), lidos do cliente gerado do OpenAPI.
import { api } from '@/api/client';

export const POSTING_TIMES_PATH = '/api/v1/projects/{project_id}/strategy/posting-times';

export function usePostingTimes(projectId: string) {
  return api.useQuery(
    'get',
    POSTING_TIMES_PATH,
    { params: { path: { project_id: projectId } } },
    { enabled: projectId !== '' },
  );
}
