// Aba Thumbnails do Estúdio (F1-T26b): grade das variantes, seleção e regeneração pela fila.
import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api } from '@/api/client';
import { EmptyState } from '@/components/EmptyState';
import { t } from '@/lib/i18n';

import { useGenerationFailure } from './useGenerationFailure';

const THUMBS_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/thumbnails';
const SELECT_PATH =
  '/api/v1/projects/{project_id}/productions/{production_id}/thumbnails/{thumbnail_id}/actions/select';
const JOBS_PATH = '/api/v1/jobs';
const REGENERATE_PATH =
  '/api/v1/projects/{project_id}/productions/{production_id}/thumbnails/actions/regenerate';

interface ThumbnailsTabProps {
  projectId: string;
  productionId: string;
}

export function ThumbnailsTab({ projectId, productionId }: ThumbnailsTabProps) {
  const path = { project_id: projectId, production_id: productionId };
  const queryClient = useQueryClient();
  const list = api.useQuery(
    'get',
    THUMBS_PATH,
    { params: { path } },
    { enabled: projectId !== '' && productionId !== '', retry: false },
  );
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['get', THUMBS_PATH] });
  const select = api.useMutation('post', SELECT_PATH, { onSuccess: refresh });
  const regenerate = api.useMutation('post', REGENERATE_PATH, {
    // O novo job vira o mais recente: o aviso de falha anterior some.
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['get', JOBS_PATH] }),
  });
  const generation = useGenerationFailure(projectId, productionId, 'thumbnail.generate');
  const [queued, setQueued] = useState(false);

  const thumbs = list.data ?? [];

  return (
    <section aria-labelledby="thumbs-title" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 id="thumbs-title" className="text-lg font-medium text-text">
          {t('studio.thumbs.title')}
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
          {t('studio.thumbs.regenerate')}
        </button>
      </div>
      {generation.failed ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('studio.thumbs.generationFailed')}
        </p>
      ) : null}
      {queued ? (
        <p role="status" className="text-sm text-muted">
          {t('studio.thumbs.queued')}
        </p>
      ) : null}
      {thumbs.length === 0 ? (
        <EmptyState title={t('studio.thumbs.empty')} />
      ) : (
        <ul className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          {thumbs.map((thumb) => (
            <li
              key={thumb.id}
              className="flex flex-col gap-2 rounded-[var(--radius-card)] border border-border bg-surface p-3"
            >
              {thumb.asset_id ? (
                <img
                  src={`/api/v1/projects/${projectId}/assets/${thumb.asset_id}/content`}
                  alt={`${t('studio.thumbs.variant')} ${String(thumb.variant_index + 1)}`}
                  className="aspect-video w-full rounded-md object-cover"
                />
              ) : (
                <p className="text-sm text-muted">{t('studio.thumbs.noImage')}</p>
              )}
              <button
                type="button"
                aria-pressed={thumb.is_selected}
                disabled={thumb.is_selected || select.isPending}
                onClick={() => {
                  select.mutate({
                    params: {
                      path: { ...path, thumbnail_id: thumb.id },
                    },
                  });
                }}
                className="rounded-md border border-border px-3 py-1.5 text-sm text-text disabled:opacity-70"
              >
                {thumb.is_selected
                  ? t('studio.thumbs.selected')
                  : `${t('studio.thumbs.choose')} ${String(thumb.variant_index + 1)}`}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
