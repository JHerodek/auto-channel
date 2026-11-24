// "Renderizar trecho" (F3-T21, passo 3): envia o intervalo, em quadros, ao render fiel.
// O resultado (vídeo do trecho) ainda não tem tela; aqui só enfileira e confirma.
import { useMutation } from '@tanstack/react-query';

import { apiRequest } from '@/api/pending';
import { t } from '@/lib/i18n';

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

export function RenderRangeButton({ projectId, productionId, playhead, totalFrames, fps }: Props) {
  const render = useMutation({
    mutationFn: () =>
      apiRequest<{ job_id: string }>(
        'POST',
        `/api/v1/projects/${projectId}/productions/${productionId}/timeline/actions/render-range`,
        { body: rangeFromPlayhead(playhead, totalFrames, fps) },
      ),
  });
  return (
    <div className="flex flex-col gap-1">
      <button
        type="button"
        disabled={render.isPending || totalFrames === 0}
        onClick={() => {
          render.mutate();
        }}
      >
        {t('editor.range.render')}
      </button>
      <p className="text-xs text-muted">{t('editor.range.note')}</p>
      {render.isSuccess ? (
        <p role="status" className="text-sm">
          {t('editor.range.queued')}
        </p>
      ) : null}
      {render.isError ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('editor.range.failed')}
        </p>
      ) : null}
    </div>
  );
}
