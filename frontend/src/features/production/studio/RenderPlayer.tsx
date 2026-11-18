// Player do render final (F1-T26a): só aparece com render pronto; antes, diz o que falta.
import { api } from '@/api/client';
import { t } from '@/lib/i18n';

const RENDER_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/render';

interface RenderPlayerProps {
  projectId: string;
  productionId: string;
}

export function RenderPlayer({ projectId, productionId }: RenderPlayerProps) {
  const render = api.useQuery(
    'get',
    RENDER_PATH,
    { params: { path: { project_id: projectId, production_id: productionId } } },
    { enabled: projectId !== '' && productionId !== '', retry: false },
  );
  const data = render.data;

  return (
    <section aria-labelledby="render-title" className="flex flex-col gap-3">
      <h2 id="render-title" className="text-lg font-medium text-text">
        {t('studio.render.title')}
      </h2>
      {data?.status === 'done' && data.output_url ? (
        <>
          <video
            controls
            preload="metadata"
            src={data.output_url}
            aria-label={t('studio.render.title')}
            className="w-full max-w-3xl rounded-md bg-black"
          >
            <track kind="captions" />
          </video>
          {data.duration_s != null ? (
            <p className="text-sm text-muted">
              {t('studio.render.duration')}: {data.duration_s.toFixed(1)} s
            </p>
          ) : null}
        </>
      ) : (
        <p className="text-sm text-muted">{t('studio.render.waiting')}</p>
      )}
    </section>
  );
}
