// Aba Shorts do Estúdio (F3-T01; tela no F3-T28): roteiro curto, vídeo 9:16 e modo vertical.
// Gerar o vídeo narra o roteiro curto e segue para o áudio mestre 9:16 e a timeline curta.
import { useQueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

const SHORTS = '/api/v1/projects/{project_id}/productions/{production_id}/shorts';
const GENERATE_SCRIPT = `${SHORTS}/actions/generate-script`;
const RENDER = `${SHORTS}/actions/render`;
const VERTICAL_MODE = `${SHORTS}/vertical-mode`;
const POLL_MS = 3000;

interface ShortsTabProps {
  projectId: string;
  productionId: string;
}

export function ShortsTab({ projectId, productionId }: ShortsTabProps) {
  const path = { project_id: projectId, production_id: productionId };
  const queryClient = useQueryClient();
  const shorts = api.useQuery(
    'get',
    SHORTS,
    { params: { path } },
    {
      enabled: projectId !== '' && productionId !== '',
      refetchInterval: (query) => {
        const status = query.state.data?.render?.status;
        return status && status !== 'done' && status !== 'failed' ? POLL_MS : false;
      },
    },
  );
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['get', SHORTS] });
  const generateScript = api.useMutation('post', GENERATE_SCRIPT, {
    onSuccess: () => void invalidate(),
  });
  const render = api.useMutation('post', RENDER, { onSuccess: () => void invalidate() });
  const vertical = api.useMutation('put', VERTICAL_MODE, { onSuccess: () => void invalidate() });

  if (shorts.isError) {
    return (
      <p role="alert" className="text-sm text-danger-fg">
        {t('shorts.loadFailed')}
      </p>
    );
  }
  const data = shorts.data;
  if (data === undefined) return <p className="text-muted">{t('shorts.loading')}</p>;

  const renderDone = data.render?.status === 'done' && data.render.asset_id;
  return (
    <section aria-labelledby="shorts-title" className="flex flex-col gap-4 p-2">
      <h2 id="shorts-title" className="text-lg font-medium">
        {t('shorts.title')}
      </h2>

      <div className="flex flex-col gap-2 text-sm">
        <p>
          <span className="font-medium">{t('shorts.script')}: </span>
          {data.script ? `${t('shorts.version')} ${String(data.script.version)}` : t('shorts.none')}
        </p>
        {data.script?.stale ? (
          <p role="status" className="text-danger-fg">
            {t('shorts.stale')}
          </p>
        ) : null}
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={!data.can_generate_script || generateScript.isPending}
            className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
            onClick={() => {
              generateScript.mutate({ params: { path } });
            }}
          >
            {t('shorts.generateScript')}
          </button>
          <button
            type="button"
            disabled={data.script === null || render.isPending}
            className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
            onClick={() => {
              render.mutate({ params: { path } });
            }}
          >
            {t('shorts.render')}
          </button>
        </div>
        {!data.can_generate_script ? <p className="text-muted">{t('shorts.needLong')}</p> : null}
      </div>

      <fieldset className="flex flex-col gap-2 text-sm">
        <legend className="font-medium">{t('shorts.vertical.label')}</legend>
        {(['blur_bg', 'crop_center'] as const).map((mode) => (
          <label key={mode} className="flex items-center gap-2">
            <input
              type="radio"
              name="vertical-mode"
              value={mode}
              checked={data.vertical_mode === mode}
              disabled={vertical.isPending}
              onChange={() => {
                vertical.mutate({ params: { path }, body: { mode } });
              }}
            />
            {t(`shorts.vertical.${mode}`)}
          </label>
        ))}
      </fieldset>

      {data.render && data.render.status !== 'done' && data.render.status !== 'failed' ? (
        <p role="status" className="text-sm text-muted">
          {t('shorts.rendering')}
        </p>
      ) : null}
      {data.render?.status === 'failed' ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('shorts.renderFailed')}
        </p>
      ) : null}
      {renderDone ? (
        <video
          controls
          aria-label={t('shorts.videoLabel')}
          src={`/api/v1/projects/${projectId}/assets/${data.render?.asset_id ?? ''}/content`}
          className="max-h-96 w-full max-w-sm rounded-md border border-border bg-surface-2"
        />
      ) : null}
    </section>
  );
}
