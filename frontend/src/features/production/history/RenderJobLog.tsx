import { useState } from 'react';

import { api } from '@/api/client';
import { QueryError } from '@/components/QueryError';
import { t } from '@/lib/i18n';

const RENDER_EVENTS_PATH =
  '/api/v1/projects/{project_id}/productions/{production_id}/renders/{render_id}/job-events';

interface RenderJobLogProps {
  projectId: string;
  productionId: string;
  renderId: string;
}

/** Painel recolhível com os logs dos jobs de um render (F3-T04, passo 4). Carrega só ao abrir. */
export function RenderJobLog({ projectId, productionId, renderId }: RenderJobLogProps) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="w-full text-sm"
      onToggle={(event) => {
        setOpen(event.currentTarget.open);
      }}
    >
      <summary className="cursor-pointer text-muted">{t('history.render.logs')}</summary>
      {open ? (
        <RenderJobEvents projectId={projectId} productionId={productionId} renderId={renderId} />
      ) : null}
    </details>
  );
}

function RenderJobEvents({ projectId, productionId, renderId }: RenderJobLogProps) {
  const events = api.useQuery('get', RENDER_EVENTS_PATH, {
    params: {
      path: { project_id: projectId, production_id: productionId, render_id: renderId },
    },
  });

  if (events.isError) {
    return (
      <QueryError message={t('history.render.logsFailed')} onRetry={() => void events.refetch()} />
    );
  }
  if (events.data === undefined)
    return <p className="text-muted">{t('history.render.logsLoading')}</p>;
  if (events.data.length === 0) {
    return <p className="text-muted">{t('history.render.logsEmpty')}</p>;
  }

  return (
    <ol className="mt-2 flex flex-col gap-1 font-mono text-xs">
      {events.data.map((event, index) => (
        <li key={`${event.at}-${String(index)}`} className="flex flex-wrap gap-2">
          <time dateTime={event.at}>{new Date(event.at).toLocaleTimeString('pt-BR')}</time>
          <span className="text-muted">{t(`history.render.level.${event.level}`)}</span>
          <span>{event.job_type}</span>
          <span>{event.message}</span>
        </li>
      ))}
    </ol>
  );
}
