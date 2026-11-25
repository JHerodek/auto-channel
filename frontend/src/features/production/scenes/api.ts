import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { apiRequest } from '@/api/pending';

type Schemas = components['schemas'];

/** Uma cena do roteiro atual (`GET .../scenes`). */
export type SceneRow = Schemas['SceneOut-Output'];

/** Estimativa do re-render (`GET .../render-plan`, F3-T02). */
export type RenderPlan = Schemas['RenderPlanOut'];

export interface SceneEdit {
  visual_query_en?: string;
  caption_text?: string;
  locked?: boolean;
  visual_source?: 'stock' | 'ai_image' | 'ai_video';
  video_prompt?: string;
  video_gen_provider?: 'comfyui' | 'veo' | null;
}

export interface JobAccepted {
  job_id: string;
}

const SCENES = (projectId: string, productionId: string) =>
  `/api/v1/projects/${projectId}/productions/${productionId}/scenes`;

export const scenesKey = (projectId: string, productionId: string) =>
  ['scenes', projectId, productionId] as const;

/** Lista de cenas do roteiro atual, na ordem da narração. */
export function useScenes(projectId: string, productionId: string) {
  return useQuery({
    queryKey: scenesKey(projectId, productionId),
    queryFn: () => apiRequest<SceneRow[]>('GET', SCENES(projectId, productionId)),
    enabled: projectId !== '' && productionId !== '',
  });
}

/** Roteiro atual (narração e seção de cada cena). O tipo vem do OpenAPI gerado. */
export function useScriptScenes(projectId: string, productionId: string) {
  return api.useQuery(
    'get',
    '/api/v1/projects/{project_id}/productions/{production_id}/script',
    { params: { path: { project_id: projectId, production_id: productionId } } },
    { enabled: projectId !== '' && productionId !== '' },
  );
}

/** Altera termo de busca, legenda ou cadeado. A resposta traz o hash novo. */
export function usePatchScene(projectId: string, productionId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ sceneId, body }: { sceneId: string; body: SceneEdit }) =>
      apiRequest<SceneRow>('PATCH', `${SCENES(projectId, productionId)}/${sceneId}`, { body }),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: scenesKey(projectId, productionId) }),
  });
}

/** Estimativa de segmentos a re-renderizar. */
export function useRenderPlan(projectId: string, productionId: string) {
  return useQuery({
    queryKey: ['render-plan', projectId, productionId],
    queryFn: () =>
      apiRequest<RenderPlan>(
        'GET',
        `/api/v1/projects/${projectId}/productions/${productionId}/render-plan`,
      ),
    enabled: projectId !== '' && productionId !== '',
  });
}

/** Re-renderiza as cenas alteradas (202 com o id do job). */
export function useRerender(projectId: string, productionId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiRequest<JobAccepted>('POST', `${SCENES(projectId, productionId)}/actions/rerender`),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ['render-plan', projectId, productionId] }),
  });
}

/** Estimativa do servidor para gerar o vídeo da cena (provedor, custo, teto do mês). */
export interface VideoEstimate {
  provider: string | null;
  cost_usd: number;
  seconds: number;
  month_spent_usd: number;
  month_cap_usd: number | null;
  would_exceed: boolean;
  needs_confirmation: boolean;
}

/** Pergunta ao servidor quanto custa gerar o vídeo da cena (a conta é toda do backend). */
export function useEstimateSceneVideo(projectId: string, productionId: string) {
  return useMutation({
    mutationFn: (sceneId: string) =>
      apiRequest<VideoEstimate>(
        'POST',
        `${SCENES(projectId, productionId)}/${sceneId}/actions/estimate-video`,
      ),
  });
}

/**
 * Gera o vídeo por IA da cena. O backend só enfileira com `confirm: true`; provedor pago exige
 * também `confirmed_cost_usd` igual ou maior que a estimativa atual (senão 409).
 */
export function useGenerateSceneVideo(projectId: string, productionId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ sceneId, costUsd }: { sceneId: string; costUsd: number }) =>
      apiRequest<JobAccepted>(
        'POST',
        `${SCENES(projectId, productionId)}/${sceneId}/actions/generate-video`,
        { body: { confirm: true, confirmed_cost_usd: costUsd } },
      ),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: scenesKey(projectId, productionId) }),
  });
}
