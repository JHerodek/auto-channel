import { useState } from 'react';

import { EmptyState } from '@/components/EmptyState';
import { QueryError } from '@/components/QueryError';
import { Skeleton } from '@/components/Skeleton';
import { t } from '@/lib/i18n';

import { useScenes, useScriptScenes } from './api';
import { RerenderBar } from './RerenderBar';
import { SceneRow } from './SceneRow';

interface ScenesTabProps {
  projectId: string;
  productionId: string;
  /** Leva à aba Roteiro (ação do estado vazio). */
  onGoToScript?: () => void;
}

/** Aba Cenas do Estúdio (`?tab=scenes`): uma linha por cena e a barra de re-render. */
export function ScenesTab({ projectId, productionId, onGoToScript }: ScenesTabProps) {
  const scenes = useScenes(projectId, productionId);
  const script = useScriptScenes(projectId, productionId);
  // Cenas editadas desde o último re-render (a barra mostra o total).
  const [changed, setChanged] = useState<Set<string>>(new Set());

  if (scenes.isError) {
    return <QueryError message={t('scenes.loadFailed')} onRetry={() => void scenes.refetch()} />;
  }
  if (scenes.data === undefined) return <Skeleton rows={4} label={t('scenes.loading')} />;
  if (scenes.data.length === 0) {
    return (
      <EmptyState
        title={t('scenes.empty.title')}
        description={t('scenes.empty.description')}
        {...(onGoToScript
          ? { action: { label: t('scenes.empty.action'), onClick: onGoToScript } }
          : {})}
      />
    );
  }

  // O contrato do roteiro não traz o id da cena: o vínculo é pela posição, não pelo índice da lista.
  const scriptByPosition = new Map(
    (script.data?.scenes ?? []).map((item) => [item.position, item] as const),
  );

  return (
    <div className="flex flex-col gap-4 pb-20">
      <ol className="flex flex-col gap-4">
        {scenes.data.map((scene) => {
          const source = scriptByPosition.get(scene.position);
          return (
            <li key={scene.id}>
              <SceneRow
                projectId={projectId}
                productionId={productionId}
                scene={scene}
                section={source?.section ?? 'body'}
                narration={source?.narration_text ?? ''}
                narrationLoading={script.isPending}
                onEdited={(sceneId) => {
                  setChanged((prev) => new Set(prev).add(sceneId));
                }}
              />
            </li>
          );
        })}
      </ol>
      <RerenderBar
        projectId={projectId}
        productionId={productionId}
        changedCount={changed.size}
        anchorSceneId={scenes.data[0]?.id ?? ''}
      />
    </div>
  );
}
