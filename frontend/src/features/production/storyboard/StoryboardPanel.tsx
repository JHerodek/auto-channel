import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

import { StoryboardPlayer } from './StoryboardPlayer';
import type { StoryboardScene } from './StoryboardPlayer';
import { SwapClip } from './SwapClip';

const STORYBOARD_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/storyboard';
const PRODUCTION_PATH = '/api/v1/projects/{project_id}/productions/{production_id}';
const ACTION_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/actions/{action}';

interface StoryboardPanelProps {
  projectId: string;
  productionId: string;
  /** Verdadeiro quando o projeto exige aprovação do storyboard antes do áudio mestre. */
  gateRequired: boolean;
}

/** Storyboard completo: player sincronizado, troca de clipe da cena escolhida e aprovação. */
export function StoryboardPanel({ projectId, productionId, gateRequired }: StoryboardPanelProps) {
  const storyboard = api.useQuery(
    'get',
    STORYBOARD_PATH,
    { params: { path: { project_id: projectId, production_id: productionId } } },
    { enabled: projectId !== '' && productionId !== '' },
  );
  const queryClient = useQueryClient();
  // Aprovar muda o estado da produção: sem atualizar a consulta, o Estúdio seguiria em "Revisão do storyboard".
  const approve = api.useMutation('post', ACTION_PATH, {
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['get', PRODUCTION_PATH] }),
  });
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const scenes: StoryboardScene[] = storyboard.data ?? [];
  const selected = scenes.find((scene) => scene.scene_id === selectedId) ?? scenes[0];

  return (
    <div className="flex flex-col gap-6">
      <StoryboardPlayer scenes={scenes} />

      {selected ? (
        <div className="flex flex-col gap-2">
          <label className="text-sm text-muted">
            {t('storyboard.swap.label')}
            <select
              value={selected.scene_id}
              onChange={(event) => {
                setSelectedId(event.target.value);
              }}
              className="ml-2 rounded-md border border-border bg-surface px-2 py-1 text-text"
            >
              {scenes.map((scene) => (
                <option key={scene.scene_id} value={scene.scene_id}>
                  {`${t('storyboard.scene')} ${String(scene.position + 1)}`}
                </option>
              ))}
            </select>
          </label>
          <SwapClip
            key={selected.scene_id}
            projectId={projectId}
            productionId={productionId}
            sceneId={selected.scene_id}
          />
        </div>
      ) : null}

      {gateRequired ? (
        <button
          type="button"
          disabled={approve.isPending || scenes.length === 0}
          onClick={() => {
            approve.mutate({
              params: {
                path: {
                  project_id: projectId,
                  production_id: productionId,
                  action: 'approve-storyboard',
                },
              },
            });
          }}
        >
          {t('storyboard.approve')}
        </button>
      ) : null}
    </div>
  );
}
