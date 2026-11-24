// "Renderizar trecho" (F3-T21, passo 3): envia o intervalo, em quadros, ao render fiel.
// Enfileira o trecho e mostra o vídeo quando o render terminar (consulta o último trecho).
import { useMutation, useQueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import { apiRequest } from '@/api/pending';
import { t } from '@/lib/i18n';
import { problemMessage } from '@/lib/problem';

const RANGE_SECONDS = 5;

interface Props {
  projectId: string;
  productionId: string;
  playhead: number;
  totalFrames: number;
  fps: number;
}

/** Intervalo de 5 s a partir do cursor, limitado ao fim da timeline. */
export function rangeFromPlayhead(playhead: number, totalFrames: number, fps: number) {
  const start = Math.min(Math.max(0, playhead), Math.max(0, totalFrames - 1));
  const end = Math.min(totalFrames, start + RANGE_SECONDS * fps);
  return { start_frame: start, end_frame: end };
}

const RANGE_RENDER =
  '/api/v1/projects/{project_id}/productions/{production_id}/timeline/range-render';
const POLL_MS = 3000;
const TERMINAL = new Set(['done', 'failed']);

export function RenderRangeButton({ projectId, productionId, playhead, totalFrames, fps }: Props) {
  const queryClient = useQueryClient();
  const range = api.useQuery(
    'get',
    RANGE_RENDER,
    { params: { path: { project_id: projectId, production_id: productionId } } },
    {
      refetchInterval: (query) => {
        const status = query.state.data?.status;
        return status && !TERMINAL.has(status) ? POLL_MS : false;
      },
    },
  );
  const render = useMutation({
    mutationFn: () =>
      apiRequest<{ job_id: string }>(
        'POST',
        `/api/v1/projects/${projectId}/productions/${productionId}/timeline/actions/render-range`,
        { body: rangeFromPlayhead(playhead, totalFrames, fps) },
      ),
    // Um trecho novo invalida o último: a consulta é refeita e o resultado antigo some.
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['get', RANGE_RENDER] }),
  });
  // Enquanto o novo trecho não chega, o resultado anterior não é mostrado.
  const stale = render.isPending || (render.isSuccess && range.isFetching);
  const errorText = render.isError
    ? (problemMessage(render.error) ?? t('editor.range.failed'))
    : null;
  return (
    <div className="flex flex-col gap-1">
      <button
        type="button"
        disabled={render.isPending || totalFrames === 0}
        aria-busy={render.isPending}
        className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
        onClick={() => {
          render.mutate();
        }}
      >
        {t('editor.range.render')}
      </button>
      <p className="text-xs text-muted">{t('editor.range.note')}</p>
      <div aria-live="polite" className="flex flex-col gap-1">
        {render.isSuccess ? (
          <p role="status" className="text-sm">
            {t('editor.range.queued')}
          </p>
        ) : null}
        {stale ? null : (
          <RangeResult
            projectId={projectId}
            status={range.data?.status ?? null}
            assetId={range.data?.asset_id ?? null}
          />
        )}
        {errorText !== null ? (
          <p role="alert" className="text-sm text-danger-fg">
            {errorText}
          </p>
        ) : null}
      </div>
    </div>
  );
}

function RangeResult({
  projectId,
  status,
  assetId,
}: {
  projectId: string;
  status: string | null;
  assetId: string | null;
}) {
  if (status === null) return null;
  if (status === 'failed') {
    return (
      <p role="alert" className="text-sm text-danger-fg">
        {t('editor.range.renderFailed')}
      </p>
    );
  }
  if (status !== 'done' || assetId === null) {
    return <p className="text-sm text-muted">{t('editor.range.rendering')}</p>;
  }
  return (
    <video
      controls
      aria-label={t('editor.range.videoLabel')}
      src={`/api/v1/projects/${projectId}/assets/${assetId}/content`}
      className="max-h-56 w-full rounded-md border border-border bg-surface-2"
    />
  );
}
