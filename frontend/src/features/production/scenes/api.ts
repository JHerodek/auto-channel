import { useQueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import type { components } from '@/api/schema';

type Schemas = components['schemas'];

/** Uma cena do roteiro atual (`GET .../scenes`). */
export type SceneRow = Schemas['SceneOut-Output'];

/** Estimativa do re-render (`GET .../render-plan`, F3-T02). */
export type RenderPlan = Schemas['RenderPlanOut'];

/** Alteração parcial de uma cena (`PATCH .../scenes/{scene_id}`). */
export type SceneEdit = Schemas['SceneIn'];

export type JobAccepted = Schemas['JobAccepted'];

/** Estimativa do servidor para gerar o vídeo da cena (provedor, custo, teto do mês). */
export type VideoEstimate = Schemas['VideoEstimateOut'];

const SCENES_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/scenes';
const SCENE_PATH = `${SCENES_PATH}/{scene_id}` as const;
const SCRIPT_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/script';
const RENDER_PLAN_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/render-plan';

function productionPath(projectId: string, productionId: string) {
  return { project_id: projectId, production_id: productionId };
}

/** Chave (prefixo) das consultas da lista de cenas, para invalidar depois de uma edição. */
export const scenesKey = (projectId: string, productionId: string) =>
  ['get', SCENES_PATH, { params: { path: productionPath(projectId, productionId) } }] as const;

/** Lista de cenas do roteiro atual, na ordem da narração. */
export function useScenes(projectId: string, productionId: string) {
  return api.useQuery(
    'get',
    SCENES_PATH,
    { params: { path: productionPath(projectId, productionId) } },
    { enabled: projectId !== '' && productionId !== '' },
  );
}

/** Roteiro atual (narração e seção de cada cena). */
export function useScriptScenes(projectId: string, productionId: string) {
  return api.useQuery(
    'get',
    SCRIPT_PATH,
    { params: { path: productionPath(projectId, productionId) } },
    { enabled: projectId !== '' && productionId !== '' },
  );
}

/** Altera termo de busca, legenda, cadeado ou origem. A resposta traz o hash novo. */
export function usePatchScene(projectId: string, productionId: string) {
  const queryClient = useQueryClient();
  const mutation = api.useMutation('patch', SCENE_PATH, {
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: scenesKey(projectId, productionId) }),
  });
  return {
    ...mutation,
    mutate: (
      variables: { sceneId: string; body: SceneEdit },
      options?: Parameters<typeof mutation.mutate>[1],
    ) => {
      mutation.mutate(
        {
          params: {
            path: { ...productionPath(projectId, productionId), scene_id: variables.sceneId },
          },
          body: variables.body,
        },
        options,
      );
    },
  };
}

/** Estimativa de segmentos a re-renderizar. */
export function useRenderPlan(projectId: string, productionId: string) {
  return api.useQuery(
    'get',
    RENDER_PLAN_PATH,
    { params: { path: productionPath(projectId, productionId) } },
    { enabled: projectId !== '' && productionId !== '' },
  );
}

/**
 * Re-renderiza as cenas alteradas (202 com o id do job). O contrato exige uma cena na rota e o
 * servidor reconstrói a linha do tempo inteira, por isso qualquer cena do roteiro atual serve.
 */
export function useRerender(projectId: string, productionId: string) {
  const queryClient = useQueryClient();
  const mutation = api.useMutation('post', `${SCENE_PATH}/actions/rerender`, {
    onSuccess: () =>
      queryClient.invalidateQueries({
        queryKey: [
          'get',
          RENDER_PLAN_PATH,
          { params: { path: productionPath(projectId, productionId) } },
        ],
      }),
  });
  return {
    ...mutation,
    mutate: (sceneId: string, options?: Parameters<typeof mutation.mutate>[1]) => {
      mutation.mutate(
        { params: { path: { ...productionPath(projectId, productionId), scene_id: sceneId } } },
        options,
      );
    },
  };
}

/** Pergunta ao servidor quanto custa gerar o vídeo da cena (a conta é toda do backend). */
export function useEstimateSceneVideo(projectId: string, productionId: string) {
  const mutation = api.useMutation('post', `${SCENE_PATH}/actions/estimate-video`);
  return {
    ...mutation,
    mutate: (sceneId: string, options?: Parameters<typeof mutation.mutate>[1]) => {
      mutation.mutate(
        { params: { path: { ...productionPath(projectId, productionId), scene_id: sceneId } } },
        options,
      );
    },
  };
}

/**
 * Gera o vídeo por IA da cena. O backend só enfileira com `confirm: true`; provedor pago exige
 * também `confirmed_cost_usd` igual ou maior que a estimativa atual (senão 409).
 */
export function useGenerateSceneVideo(projectId: string, productionId: string) {
  const queryClient = useQueryClient();
  const mutation = api.useMutation('post', `${SCENE_PATH}/actions/generate-video`, {
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: scenesKey(projectId, productionId) }),
  });
  return {
    ...mutation,
    mutate: (
      variables: { sceneId: string; costUsd: number },
      options?: Parameters<typeof mutation.mutate>[1],
    ) => {
      mutation.mutate(
        {
          params: {
            path: { ...productionPath(projectId, productionId), scene_id: variables.sceneId },
          },
          body: { confirm: true, confirmed_cost_usd: variables.costUsd },
        },
        options,
      );
    },
  };
}

/** Busca candidatos de clipe para a cena (202 com o id do job). */
export function useSearchSceneClip(projectId: string, productionId: string) {
  const mutation = api.useMutation('post', `${SCENE_PATH}/actions/search`);
  return {
    ...mutation,
    mutate: (
      variables: { sceneId: string; query: string },
      options?: Parameters<typeof mutation.mutate>[1],
    ) => {
      mutation.mutate(
        {
          params: {
            path: { ...productionPath(projectId, productionId), scene_id: variables.sceneId },
          },
          body: { query: variables.query },
        },
        options,
      );
    },
  };
}

/** Aplica o candidato escolhido à cena (202 com o id do job). */
export function usePickSceneClip(projectId: string, productionId: string) {
  const mutation = api.useMutation('post', `${SCENE_PATH}/actions/pick`);
  return {
    ...mutation,
    mutate: (
      variables: { sceneId: string; query: string; externalId: string },
      options?: Parameters<typeof mutation.mutate>[1],
    ) => {
      mutation.mutate(
        {
          params: {
            path: { ...productionPath(projectId, productionId), scene_id: variables.sceneId },
          },
          body: { query: variables.query, external_id: variables.externalId },
        },
        options,
      );
    },
  };
}
