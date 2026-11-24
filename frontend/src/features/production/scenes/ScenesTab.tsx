import { useState } from 'react';

import { EmptyState } from '@/components/EmptyState';
import { QueryError } from '@/components/QueryError';
import { t } from '@/lib/i18n';

import { useScenes, useScriptScenes } from './api';
import { RerenderBar } from './RerenderBar';
import { SceneRow } from './SceneRow';

interface ScenesTabProps {
  projectId: string;
  productionId: string;
}

// TODO(F3-T28): documentar a aba Cenas no manual (docs/manual/).
/** Aba Cenas do Estúdio (`?tab=scenes`): uma linha por cena e a barra de re-render. */
export function ScenesTab({ projectId, productionId }: ScenesTabProps) {
  const scenes = useScenes(projectId, productionId);
  const script = useScriptScenes(projectId, productionId);
  // Cenas editadas desde o último re-render (a barra mostra o total).
  const [changed, setChanged] = useState<Set<string>>(new Set());

  if (scenes.isError) {
    return <QueryError message={t('scenes.loadFailed')} onRetry={() => void scenes.refetch()} />;
  }
  if (scenes.data === undefined) return <p className="text-muted">{t('scenes.loading')}</p>;
  if (scenes.data.length === 0) {
    return (
      <EmptyState title={t('scenes.empty.title')} description={t('scenes.empty.description')} />
    );
  }

  const scriptScenes = script.data?.scenes ?? [];

  return (
    <div className="flex flex-col gap-4 pb-20">
      {script.isError ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('scenes.scriptFailed')}
        </p>
      ) : null}
      <ol className="flex flex-col gap-4">
        {scenes.data.map((scene, index) => {
          const source = scriptScenes[index];
          return (
            <li key={scene.id}>
              <SceneRow
                projectId={projectId}
                productionId={productionId}
                scene={scene}
                section={source?.section ?? 'body'}
                narration={source?.narration_text ?? ''}
                onEdited={(sceneId) => {
                  setChanged((prev) => new Set(prev).add(sceneId));
                }}
              />
            </li>
          );
        })}
      </ol>
      <RerenderBar projectId={projectId} productionId={productionId} changedCount={changed.size} />
    </div>
  );
}
