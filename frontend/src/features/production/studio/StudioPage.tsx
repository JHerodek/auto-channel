import { useQueryClient } from '@tanstack/react-query';
import { useParams, useSearchParams } from 'react-router-dom';

import { api } from '@/api/client';
import type { paths } from '@/api/schema';
import { QueryError } from '@/components/QueryError';
import { t } from '@/lib/i18n';

import { ComplianceTab } from './ComplianceTab';
import { RenderPlayer } from './RenderPlayer';
import { StoryboardPanel } from '../storyboard/StoryboardPanel';
import { HistoryTab } from '../history/HistoryTab';
import { ScenesTab } from '../scenes/ScenesTab';
import { ScriptTab } from './ScriptTab';
import { SeoTab } from './SeoTab';
import { ThumbnailsTab } from './ThumbnailsTab';
import { EditorTab } from '@/features/editor/EditorTab';
import { ShortsTab } from './ShortsTab';
import { VoiceTab } from './VoiceTab';
import { parseTab, STUDIO_TABS } from './tabs';

type ActionName =
  paths['/api/v1/projects/{project_id}/productions/{production_id}/actions/{action}']['post']['parameters']['path']['action'];

const PRODUCTION_PATH = '/api/v1/projects/{project_id}/productions/{production_id}';
const ACTION_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/actions/{action}';
// Ações com botão próprio dentro da aba (não aparecem no cabeçalho).
// Estados em que a fila está trabalhando: a tela acompanha até virar um estado de descanso.
const TRANSIENT_STATUSES = new Set([
  'IDEA_APPROVED',
  'SCRIPTING',
  'PRODUCING',
  'SCHEDULED',
  'PUBLISHING',
]);
// `schedule` e `export` têm painel próprio (data, confirmação e conformidade) na aba Conformidade.
const TAB_OWNED_ACTIONS = new Set(['approve-script', 'regenerate-script', 'schedule', 'export']);

/** Estúdio da produção (F1-T26a): cabeçalho com ações permitidas e abas em `?tab=`. */
export default function StudioPage() {
  const { slug = '', productionId = '' } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const tab = parseTab(searchParams.get('tab'));
  const queryClient = useQueryClient();
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const project = projects.data?.items.find((item) => item.slug === slug);
  const projectId = project?.id ?? '';
  const timeZone = project?.timezone ?? 'UTC';
  const production = api.useQuery(
    'get',
    PRODUCTION_PATH,
    { params: { path: { project_id: projectId, production_id: productionId } } },
    {
      enabled: projectId !== '' && productionId !== '',
      // A fila muda o estado sem avisar a tela: enquanto a produção está em transição, pergunta de novo.
      refetchInterval: (query) =>
        query.state.data && TRANSIENT_STATUSES.has(query.state.data.status) ? 2000 : false,
    },
  );
  const action = api.useMutation('post', ACTION_PATH, {
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['get', PRODUCTION_PATH] }),
  });

  if (production.isError) return <QueryError message={t('studio.load.failed')} />;
  const data = production.data;
  if (data === undefined) return <p className="text-muted">{t('studio.loading')}</p>;

  const allowedActions = data.allowed_actions ?? [];
  const headerActions = allowedActions.filter((name) => !TAB_OWNED_ACTIONS.has(name));

  return (
    <section className="flex flex-col gap-6" aria-labelledby="studio-title">
      <header className="flex flex-col gap-3">
        <div className="flex flex-wrap items-baseline gap-3">
          <h1 id="studio-title" className="text-2xl font-semibold text-text">
            {data.working_title}
          </h1>
          <span className="rounded-md border border-border px-2 py-0.5 text-sm text-muted">
            {t(`studio.status.${data.status}`)}
          </span>
        </div>
        {headerActions.length > 0 ? (
          <div className="flex flex-wrap gap-2">
            {headerActions.map((name) => (
              <button
                key={name}
                type="button"
                disabled={action.isPending}
                onClick={() => {
                  action.mutate({
                    params: {
                      path: {
                        project_id: projectId,
                        production_id: productionId,
                        action: name as ActionName,
                      },
                    },
                  });
                }}
                className="rounded-md border border-border px-3 py-1.5 text-sm text-text hover:bg-surface"
              >
                {t(`studio.action.${name}`)}
              </button>
            ))}
          </div>
        ) : null}
        {action.isError ? (
          <p role="alert" className="text-sm text-danger-fg">
            {t('studio.action.failed')}
          </p>
        ) : null}
      </header>

      <div
        role="tablist"
        aria-label={t('studio.tabs.label')}
        className="flex flex-wrap gap-1 border-b border-border"
      >
        {STUDIO_TABS.map((name) => (
          <button
            key={name}
            id={`studio-tab-${name}`}
            type="button"
            role="tab"
            aria-selected={tab === name}
            aria-controls="studio-panel"
            tabIndex={tab === name ? 0 : -1}
            onClick={() => {
              setSearchParams({ tab: name });
            }}
            className={
              tab === name
                ? 'border-b-2 border-accent px-3 py-2 text-sm font-medium text-text'
                : 'px-3 py-2 text-sm text-muted hover:text-text'
            }
          >
            {t(`studio.tabs.${name}`)}
          </button>
        ))}
      </div>

      <div id="studio-panel" role="tabpanel" aria-labelledby={`studio-tab-${tab}`}>
        {tab === 'script' ? (
          <ScriptTab
            projectId={projectId}
            productionId={productionId}
            allowedActions={allowedActions}
          />
        ) : null}
        {tab === 'voice' ? (
          <div className="flex flex-col gap-8">
            <VoiceTab projectId={projectId} productionId={productionId} />
            <RenderPlayer projectId={projectId} productionId={productionId} />
          </div>
        ) : null}
        {tab === 'seo' ? <SeoTab projectId={projectId} productionId={productionId} /> : null}
        {tab === 'thumbnails' ? (
          <ThumbnailsTab projectId={projectId} productionId={productionId} />
        ) : null}
        {tab === 'compliance' ? (
          <ComplianceTab
            projectId={projectId}
            productionId={productionId}
            timeZone={timeZone}
            allowedActions={allowedActions}
          />
        ) : null}
        {tab === 'scenes' ? (
          <ScenesTab
            projectId={projectId}
            productionId={productionId}
            onGoToScript={() => {
              setSearchParams({ tab: 'script' });
            }}
          />
        ) : null}
        {tab === 'editor' ? <EditorTab projectId={projectId} productionId={productionId} /> : null}
        {tab === 'shorts' ? <ShortsTab projectId={projectId} productionId={productionId} /> : null}

        {tab === 'storyboard' ? (
          <StoryboardPanel
            projectId={projectId}
            productionId={productionId}
            gateRequired={data.status === 'STORYBOARD_REVIEW'}
          />
        ) : null}
        {tab === 'history' ? (
          <HistoryTab projectId={projectId} productionId={productionId} />
        ) : null}
      </div>
    </section>
  );
}
