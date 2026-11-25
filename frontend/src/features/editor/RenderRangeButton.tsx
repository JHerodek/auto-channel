// "Renderizar trecho" (F3-T21, passo 3): prévia fiel de até 10 s pelo mesmo compilador do render
// final. O trecho vem da régua (arrastar) ou dos campos de tempo do diálogo; o progresso do job
// chega pelo SSE (`job.updated`), com consulta lenta só se o navegador não tiver EventSource.
import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';

import { api } from '@/api/client';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { JOB_RULE, useEventStream } from '@/hooks/useEventStream';
import { t } from '@/lib/i18n';
import { problemMessage } from '@/lib/problem';

import { JobProgress } from '../queue/JobProgress';
import { MAX_RANGE_SECONDS } from './timelineMath';

const RANGE_SECONDS = 5;
const RANGE_RENDER =
  '/api/v1/projects/{project_id}/productions/{production_id}/timeline/range-render';
const RENDER_RANGE =
  '/api/v1/projects/{project_id}/productions/{production_id}/timeline/actions/render-range';
const JOB_PATH = '/api/v1/jobs/{job_id}';
const FALLBACK_POLL_MS = 3000;
const TERMINAL = new Set(['succeeded', 'failed', 'dead', 'cancelled']);

interface Props {
  projectId: string;
  productionId: string;
  playhead: number;
  totalFrames: number;
  fps: number;
  /** Trecho escolhido na régua (em quadros); sem ele, 5 s a partir do cursor. */
  range?: { start: number; end: number } | null;
}

/** Intervalo de 5 s a partir do cursor, limitado ao fim da timeline. */
export function rangeFromPlayhead(playhead: number, totalFrames: number, fps: number) {
  const start = Math.min(Math.max(0, playhead), Math.max(0, totalFrames - 1));
  const end = Math.min(totalFrames, start + RANGE_SECONDS * fps);
  return { start_frame: start, end_frame: end };
}

function toSeconds(frames: number, fps: number): string {
  return String(Math.round((frames / fps) * 10) / 10);
}

/** Lê o `job_id` da resposta 202 (o contrato não tipa o corpo). */
function jobIdOf(accepted: unknown): string | null {
  if (typeof accepted !== 'object' || accepted === null || !('job_id' in accepted)) return null;
  return typeof accepted.job_id === 'string' ? accepted.job_id : null;
}

/** Abre o SSE de jobs enquanto o diálogo está aberto; o `job.updated` invalida a consulta do job. */
function JobStream() {
  useEventStream(undefined, [JOB_RULE]);
  return null;
}

export function RenderRangeButton(props: Props) {
  const [open, setOpen] = useState(false);
  return (
    <div className="flex flex-col gap-1">
      <button
        type="button"
        aria-haspopup="dialog"
        disabled={props.totalFrames === 0}
        className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
        onClick={() => {
          setOpen(true);
        }}
      >
        {t('editor.range.open')}
      </button>
      {open ? (
        <RangeDialog
          {...props}
          onClose={() => {
            setOpen(false);
          }}
        />
      ) : null}
    </div>
  );
}

function RangeDialog({
  projectId,
  productionId,
  playhead,
  totalFrames,
  fps,
  range,
  onClose,
}: Props & { onClose: () => void }) {
  const queryClient = useQueryClient();
  const initial = range
    ? { start_frame: range.start, end_frame: range.end }
    : rangeFromPlayhead(playhead, totalFrames, fps);
  const [startS, setStartS] = useState(toSeconds(initial.start_frame, fps));
  const [endS, setEndS] = useState(toSeconds(initial.end_frame, fps));
  const [jobId, setJobId] = useState<string | null>(null);
  const path = { project_id: projectId, production_id: productionId };

  const startFrame = Math.round(Number(startS.replace(',', '.')) * fps);
  const endFrame = Math.round(Number(endS.replace(',', '.')) * fps);
  const valid =
    Number.isFinite(startFrame) &&
    Number.isFinite(endFrame) &&
    startFrame >= 0 &&
    endFrame > startFrame &&
    endFrame - startFrame <= MAX_RANGE_SECONDS * fps &&
    endFrame <= totalFrames;

  const hasEventSource = typeof EventSource !== 'undefined';
  const job = api.useQuery(
    'get',
    JOB_PATH,
    { params: { path: { job_id: jobId ?? '' } } },
    {
      enabled: jobId !== null,
      refetchInterval: (query) => {
        const status = query.state.data?.status;
        if (hasEventSource || (status && TERMINAL.has(status))) return false;
        return FALLBACK_POLL_MS;
      },
    },
  );
  const status = job.data?.status;
  const finished = status !== undefined && TERMINAL.has(status);
  const rendering = jobId !== null && !finished;

  const result = api.useQuery('get', RANGE_RENDER, { params: { path } });
  const render = api.useMutation('post', RENDER_RANGE, {
    // Um trecho novo invalida o último: a consulta é refeita quando o job terminar.
    onSuccess: (accepted) => {
      setJobId(jobIdOf(accepted));
    },
  });

  useEffect(() => {
    if (status === 'succeeded') {
      void queryClient.invalidateQueries({ queryKey: ['get', RANGE_RENDER] });
    }
  }, [status, queryClient]);

  const errorText = render.isError
    ? (problemMessage(render.error) ?? t('editor.range.failed'))
    : null;
  // Enquanto o novo trecho não chega, o resultado anterior não é mostrado.
  const showResult = jobId === null || status === 'succeeded';

  return (
    <ConfirmDialog
      open
      title={t('editor.range.title')}
      confirmLabel={t('editor.range.render')}
      cancelLabel={t('editor.range.close')}
      confirmDisabled={!valid || render.isPending || rendering}
      onCancel={onClose}
      onConfirm={() => {
        render.mutate({
          params: { path },
          body: { start_frame: startFrame, end_frame: endFrame },
        });
      }}
      description={
        <div className="flex flex-col gap-3">
          <JobStream />
          <p className="text-xs text-muted">{t('editor.range.note')}</p>
          <p className="text-xs text-muted">
            {t('editor.range.hint').replace('{max}', String(MAX_RANGE_SECONDS))}
          </p>
          <div className="flex gap-3">
            <label className="flex flex-col gap-1 text-sm">
              {t('editor.range.start')}
              <input
                type="number"
                min={0}
                step={0.1}
                value={startS}
                onChange={(event) => {
                  setStartS(event.target.value);
                }}
                className="rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1 text-text"
              />
            </label>
            <label className="flex flex-col gap-1 text-sm">
              {t('editor.range.end')}
              <input
                type="number"
                min={0}
                step={0.1}
                value={endS}
                onChange={(event) => {
                  setEndS(event.target.value);
                }}
                className="rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1 text-text"
              />
            </label>
          </div>
          {valid ? null : (
            <p role="alert" className="text-sm text-danger-fg">
              {t('editor.range.invalid').replace('{max}', String(MAX_RANGE_SECONDS))}
            </p>
          )}
          <div aria-live="polite" className="flex flex-col gap-1">
            {rendering ? (
              <>
                <p role="status" className="text-sm text-text">
                  {t('editor.range.rendering')}
                </p>
                <JobProgress
                  value={job.data?.progress ?? null}
                  message={job.data?.progress_message ?? null}
                />
              </>
            ) : null}
            {status === 'failed' || status === 'dead' || status === 'cancelled' ? (
              <p role="alert" className="text-sm text-danger-fg">
                {t('editor.range.renderFailed')}
              </p>
            ) : null}
            {showResult && result.data?.status === 'done' && result.data.asset_id ? (
              <video
                controls
                aria-label={t('editor.range.videoLabel')}
                src={`/api/v1/projects/${projectId}/assets/${result.data.asset_id}/content`}
                className="max-h-56 w-full rounded-md border border-border bg-surface-2"
              />
            ) : null}
            {errorText !== null ? (
              <p role="alert" className="text-sm text-danger-fg">
                {errorText}
              </p>
            ) : null}
          </div>
        </div>
      }
    />
  );
}
