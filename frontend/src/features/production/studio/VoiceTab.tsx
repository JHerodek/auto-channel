// Aba Narração do Estúdio (F1-T26a): áudio por cena e regeneração pela fila.
import { useState } from 'react';

import { api } from '@/api/client';
import { EmptyState } from '@/components/EmptyState';
import { t } from '@/lib/i18n';

const STORYBOARD_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/storyboard';
const REGENERATE_PATH =
  '/api/v1/projects/{project_id}/productions/{production_id}/voice/actions/regenerate';

interface VoiceTabProps {
  projectId: string;
  productionId: string;
}

/** Narração por cena. O storyboard já traz o `audio_url` de cada cena. */
export function VoiceTab({ projectId, productionId }: VoiceTabProps) {
  const path = { project_id: projectId, production_id: productionId };
  const scenes = api.useQuery(
    'get',
    STORYBOARD_PATH,
    { params: { path } },
    { enabled: projectId !== '' && productionId !== '', retry: false },
  );
  const regenerate = api.useMutation('post', REGENERATE_PATH);
  const [queued, setQueued] = useState(false);

  const audioScenes = (scenes.data ?? []).filter((scene) => scene.audio_url);

  return (
    <section aria-labelledby="voice-title" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 id="voice-title" className="text-lg font-medium text-text">
          {t('studio.voice.title')}
        </h2>
        <button
          type="button"
          disabled={regenerate.isPending}
          onClick={() => {
            regenerate.mutate(
              { params: { path } },
              {
                onSuccess: () => {
                  setQueued(true);
                },
              },
            );
          }}
          className="rounded-md border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
        >
          {t('studio.voice.regenerate')}
        </button>
      </div>
      {queued ? (
        <p role="status" className="text-sm text-muted">
          {t('studio.voice.queued')}
        </p>
      ) : null}
      {regenerate.isError ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('studio.voice.regenerateFailed')}
        </p>
      ) : null}
      {audioScenes.length === 0 ? (
        <EmptyState title={t('studio.voice.empty')} />
      ) : (
        <ol className="flex flex-col gap-3">
          {audioScenes.map((scene) => (
            <li key={scene.scene_id} className="flex flex-col gap-1">
              <span className="text-sm text-muted">
                {t('studio.script.scene')} {scene.position + 1}
              </span>
              <audio controls preload="none" src={scene.audio_url ?? undefined} className="w-full">
                <track kind="captions" />
              </audio>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
