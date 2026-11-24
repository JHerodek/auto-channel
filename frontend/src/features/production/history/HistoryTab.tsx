import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api } from '@/api/client';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { EmptyState } from '@/components/EmptyState';
import { QueryError } from '@/components/QueryError';
import { t } from '@/lib/i18n';

import { RenderJobLog } from './RenderJobLog';
import { ScriptCompare } from './ScriptCompare';

const HISTORY_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/history';
const SCRIPTS_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/scripts';
const RESTORE_PATH =
  '/api/v1/projects/{project_id}/productions/{production_id}/scripts/{version}/actions/restore';
const PRODUCTION_PATH = '/api/v1/projects/{project_id}/productions/{production_id}';

/** Tipos conhecidos do histórico; cada um tem ícone e texto (nunca só cor). */
const KINDS = ['script', 'seo', 'voice', 'render', 'approval', 'transition'] as const;
const ICONS: Record<string, string> = {
  script: '✎',
  seo: '#',
  voice: '♪',
  render: '▶',
  approval: '✔',
  transition: '→',
};

interface HistoryTabProps {
  projectId: string;
  productionId: string;
}

function kindLabel(kind: string): string {
  return (KINDS as readonly string[]).includes(kind) ? t(`history.kind.${kind}`) : kind;
}

function errorTitle(error: unknown): string {
  const title = (error as { title?: unknown } | null)?.title;
  return typeof title === 'string' ? title : t('history.restore.failed');
}

/** Aba Histórico: linha do tempo da produção, filtro por tipo e restauração de versão de roteiro. */
export function HistoryTab({ projectId, productionId }: HistoryTabProps) {
  const queryClient = useQueryClient();
  const [kind, setKind] = useState<string>('all');
  const [cursors, setCursors] = useState<(string | null)[]>([null]);
  const cursor = cursors[cursors.length - 1] ?? null;
  const [restoreTarget, setRestoreTarget] = useState<{ refId: string } | null>(null);
  const [failure, setFailure] = useState<string | null>(null);

  const history = api.useQuery(
    'get',
    HISTORY_PATH,
    {
      params: {
        path: { project_id: projectId, production_id: productionId },
        query: { limit: 30, cursor },
      },
    },
    { enabled: projectId !== '' && productionId !== '' },
  );
  const versions = api.useQuery(
    'get',
    SCRIPTS_PATH,
    { params: { path: { project_id: projectId, production_id: productionId } } },
    { enabled: projectId !== '' && productionId !== '' },
  );
  const restore = api.useMutation('post', RESTORE_PATH, {
    onSuccess: () => {
      setRestoreTarget(null);
      void queryClient.invalidateQueries({ queryKey: ['get', HISTORY_PATH] });
      void queryClient.invalidateQueries({ queryKey: ['get', PRODUCTION_PATH] });
      void queryClient.invalidateQueries({ queryKey: ['get', SCRIPTS_PATH] });
    },
    onError: (error) => {
      setRestoreTarget(null);
      setFailure(errorTitle(error));
    },
  });

  if (history.isError) {
    return <QueryError message={t('history.loadFailed')} onRetry={() => void history.refetch()} />;
  }
  if (history.data === undefined) return <p className="text-muted">{t('history.loading')}</p>;

  const page = history.data;
  const items = page.items.filter((item) => kind === 'all' || item.kind === kind);
  // Restaurar precisa do número da versão; o histórico traz o id da versão em `ref_id`.
  const versionOf = new Map((versions.data ?? []).map((v) => [v.id, v.version]));
  const versionNumbers = (versions.data ?? []).map((v) => v.version).sort((x, y) => x - y);
  const knownKinds = new Set<string>(KINDS);
  const extraKinds = Array.from(new Set(page.items.map((item) => item.kind))).filter(
    (k) => !knownKinds.has(k),
  );

  return (
    <section aria-labelledby="history-title" className="flex flex-col gap-4">
      <h2 id="history-title" className="text-lg font-semibold">
        {t('history.title')}
      </h2>
      {failure ? (
        <p role="alert" className="text-sm text-danger-fg">
          {failure}
        </p>
      ) : null}
      <label className="flex w-fit items-center gap-2 text-sm text-muted">
        {t('history.filter')}
        <select
          value={kind}
          onChange={(event) => {
            setKind(event.target.value);
          }}
          className="rounded-md border border-border bg-surface px-2 py-1 text-text"
        >
          <option value="all">{t('history.filter.all')}</option>
          {[...KINDS, ...extraKinds].map((k) => (
            <option key={k} value={k}>
              {kindLabel(k)}
            </option>
          ))}
        </select>
      </label>

      {items.length === 0 ? (
        <EmptyState title={t('history.empty.title')} description={t('history.empty.description')} />
      ) : (
        <ol className="flex flex-col gap-2">
          {items.map((item) => {
            const version = item.kind === 'script' ? versionOf.get(item.ref_id) : undefined;
            return (
              <li
                key={`${item.kind}-${item.ref_id}-${item.at}`}
                className="flex flex-wrap items-center gap-3 rounded-md border border-border bg-surface p-3"
              >
                <span aria-hidden="true" className="w-5 text-center">
                  {ICONS[item.kind] ?? '•'}
                </span>
                <span className="rounded-md border border-border px-2 py-0.5 text-xs text-muted">
                  {kindLabel(item.kind)}
                </span>
                <span className="flex-1">{item.label}</span>
                <time dateTime={item.at} className="text-sm text-muted">
                  {new Date(item.at).toLocaleString('pt-BR')}
                </time>
                {item.kind === 'render' ? (
                  <RenderJobLog
                    projectId={projectId}
                    productionId={productionId}
                    renderId={item.ref_id}
                  />
                ) : null}
                {version !== undefined ? (
                  <button
                    type="button"
                    disabled={restore.isPending}
                    onClick={() => {
                      setRestoreTarget({ refId: item.ref_id });
                    }}
                  >
                    {t('history.restore')}
                  </button>
                ) : null}
              </li>
            );
          })}
        </ol>
      )}

      <div className="flex gap-2">
        {cursors.length > 1 ? (
          <button
            type="button"
            onClick={() => {
              setCursors((prev) => prev.slice(0, -1));
            }}
          >
            {t('history.newer')}
          </button>
        ) : null}
        {page.next_cursor ? (
          <button
            type="button"
            onClick={() => {
              setCursors((prev) => [...prev, page.next_cursor ?? null]);
            }}
          >
            {t('history.older')}
          </button>
        ) : null}
      </div>

      <ScriptCompare projectId={projectId} productionId={productionId} versions={versionNumbers} />

      <ConfirmDialog
        open={restoreTarget !== null}
        title={t('history.restore.title')}
        description={t('history.restore.description')}
        confirmLabel={t('history.restore.confirm')}
        onCancel={() => {
          setRestoreTarget(null);
        }}
        onConfirm={() => {
          if (!restoreTarget) return;
          const version = versionOf.get(restoreTarget.refId);
          if (version === undefined) return;
          setFailure(null);
          restore.mutate({
            params: { path: { project_id: projectId, production_id: productionId, version } },
          });
        }}
      />
    </section>
  );
}
