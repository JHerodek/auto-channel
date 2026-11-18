// Estado e desconexão da conta do YouTube de um projeto, compartilhados entre o Estúdio
// (Pronto para publicar) e Configurações › Contas conectadas.
import { useQueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import type { components } from '@/api/schema';

type PublishingStatus = components['schemas']['PublishingStatusOut'];
type Interval = number | false | ((data: PublishingStatus | undefined) => number | false);

export const PUBLISHING_PATH = '/api/v1/projects/{project_id}/publishing-status';
export const DISCONNECT_PATH = '/api/v1/projects/{project_id}/oauth/youtube/actions/disconnect';

/** Estado da conta do YouTube (`connected`, `audit_approved`); `refetchInterval` liga o polling. */
export function usePublishingStatus(projectId: string, refetchInterval: Interval = false) {
  return api.useQuery(
    'get',
    PUBLISHING_PATH,
    { params: { path: { project_id: projectId } } },
    {
      enabled: projectId !== '',
      retry: false,
      refetchInterval:
        typeof refetchInterval === 'function'
          ? (query) => refetchInterval(query.state.data)
          : refetchInterval,
    },
  );
}

/** Mutation de desconexão: ao concluir, o estado de publicação é recarregado. */
export function useYoutubeDisconnect() {
  const queryClient = useQueryClient();
  return api.useMutation('post', DISCONNECT_PATH, {
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['get', PUBLISHING_PATH] }),
  });
}
