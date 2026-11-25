import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api } from '@/api/client';
import { Button } from '@/components/Button';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { EmptyState } from '@/components/EmptyState';
import { QueryError } from '@/components/QueryError';
import { Skeleton } from '@/components/Skeleton';
import { useToast } from '@/components/Toaster';
import { t } from '@/lib/i18n';

const HISTORY_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/history';
const SCRIPTS_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/scripts';
const RESTORE_PATH =
  '/api/v1/projects/{project_id}/productions/{production_id}/scripts/{version}/actions/restore';
const PRODUCTION_PATH = '/api/v1/projects/{project_id}/productions/{production_id}';
const TIMELINE_VERSIONS_PATH =
  '/api/v1/projects/{project_id}/productions/{production_id}/timeline/versions';
const TIMELINE_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/timeline';
const TIMELINE_RESTORE_PATH = `${TIMELINE_VERSIONS_PATH}/{version}/actions/restore` as const;
const COMPARE_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/scripts/compare';
const RENDER_LOGS_PATH =
  '/api/v1/projects/{project_id}/productions/{production_id}/renders/{render_id}/logs';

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

/** Tradução se a chave existe; senão o valor bruto (evita mostrar a chave crua). */
function knownOr(key: string, fallback: string): string {
  const text = t(key);
  return text === key ? fallback : text;
}

function errorTitle(error: unknown): string {
  const title = (error as { title?: unknown } | null)?.title;
  return typeof title === 'string' ? title : t('history.restore.failed');
}

/** Aba Histórico: linha do tempo da produção, filtro por tipo e restauração de versão de roteiro. */
export function HistoryTab({ projectId, productionId }: HistoryTabProps) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const [kind, setKind] = useState<string>('all');
  const [cursors, setCursors] = useState<(string | null)[]>([null]);
  const cursor = cursors[cursors.length - 1] ?? null;
  const [restoreTarget, setRestoreTarget] = useState<{ refId: string } | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [compareA, setCompareA] = useState<number | null>(null);
  const [compareB, setCompareB] = useState<number | null>(null);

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
      toast.show(t('history.restore.done'), 'success');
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

  const comparing = compareA !== null && compareB !== null && compareA !== compareB;
  const diff = api.useQuery(
    'get',
    COMPARE_PATH,
    {
      params: {
        path: { project_id: projectId, production_id: productionId },
        query: { a: compareA ?? 1, b: compareB ?? 1 },
      },
    },
    { enabled: comparing && projectId !== '' && productionId !== '' },
  );

  if (history.isError) {
    return <QueryError message={t('history.loadFailed')} onRetry={() => void history.refetch()} />;
  }
  if (history.data === undefined) return <Skeleton rows={4} label={t('history.loading')} />;

  const page = history.data;
  const items = page.items.filter((item) => kind === 'all' || item.kind === kind);
  // Restaurar precisa do número da versão; o histórico traz o id da versão em `ref_id`.
  const versionOf = new Map((versions.data ?? []).map((v) => [v.id, v.version]));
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
        <EmptyState
          title={t('history.empty.title')}
          description={t('history.empty.description')}
          action={
            kind === 'all'
              ? { label: t('history.empty.refresh'), onClick: () => void history.refetch() }
              : {
                  label: t('history.empty.clearFilter'),
                  onClick: () => {
                    setKind('all');
                  },
                }
          }
        />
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
                  <RenderLogs
                    projectId={projectId}
                    productionId={productionId}
                    renderId={item.ref_id}
                    label={item.label}
                  />
                ) : null}
                {version !== undefined ? (
                  <Button
                    disabled={restore.isPending}
                    onClick={() => {
                      setRestoreTarget({ refId: item.ref_id });
                    }}
                  >
                    {t('history.restore')}
                  </Button>
                ) : null}
              </li>
            );
          })}
        </ol>
      )}

      <div className="flex gap-2">
        {cursors.length > 1 ? (
          <Button
            onClick={() => {
              setCursors((prev) => prev.slice(0, -1));
            }}
          >
            {t('history.newer')}
          </Button>
        ) : null}
        {page.next_cursor ? (
          <Button
            onClick={() => {
              setCursors((prev) => [...prev, page.next_cursor ?? null]);
            }}
          >
            {t('history.older')}
          </Button>
        ) : null}
      </div>

      <CompareVersions
        versions={(versions.data ?? []).map((v) => v.version)}
        a={compareA}
        b={compareB}
        onA={setCompareA}
        onB={setCompareB}
        comparing={comparing}
        diff={diff.data}
        failed={diff.isError}
      />

      <EditorVersions projectId={projectId} productionId={productionId} />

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

interface SceneDiffView {
  status: string;
  before_position: number | null;
  after_position: number | null;
  words: { op: string; text: string }[];
}

/** Trecho de texto: acrescentado sublinhado, removido riscado (não só cor, F3-T04). */
function WordChanges({ words }: { words: { op: string; text: string }[] }) {
  return (
    <p className="text-sm">
      {words.map((word, index) => {
        if (word.op === 'insert') {
          return (
            <span key={index}>
              <ins className="text-text underline decoration-2">{word.text}</ins>
              <span className="sr-only"> ({t('history.compare.added')})</span>{' '}
            </span>
          );
        }
        if (word.op === 'delete') {
          return (
            <span key={index}>
              <del className="text-muted line-through">{word.text}</del>
              <span className="sr-only"> ({t('history.compare.removed')})</span>{' '}
            </span>
          );
        }
        return <span key={index}>{word.text} </span>;
      })}
    </p>
  );
}

interface CompareVersionsProps {
  versions: number[];
  a: number | null;
  b: number | null;
  onA: (version: number | null) => void;
  onB: (version: number | null) => void;
  comparing: boolean;
  diff: SceneDiffView[] | undefined;
  failed: boolean;
}

/** Comparação de duas versões do roteiro, cena a cena (F3-T04, passo 4). */
function CompareVersions({
  versions,
  a,
  b,
  onA,
  onB,
  comparing,
  diff,
  failed,
}: CompareVersionsProps) {
  const select = (label: string, value: number | null, onChange: (v: number | null) => void) => (
    <label className="flex items-center gap-2 text-sm text-muted">
      {label}
      <select
        value={value ?? ''}
        onChange={(event) => {
          onChange(event.target.value === '' ? null : Number(event.target.value));
        }}
        className="rounded-md border border-border bg-surface px-2 py-1 text-text"
      >
        <option value="">—</option>
        {versions.map((version) => (
          <option key={version} value={version}>
            v{version}
          </option>
        ))}
      </select>
    </label>
  );

  return (
    <section aria-labelledby="compare-title" className="flex flex-col gap-3">
      <h3 id="compare-title" className="font-medium">
        {t('history.compare.title')}
      </h3>
      <div className="flex flex-wrap gap-4">
        {select(t('history.compare.a'), a, onA)}
        {select(t('history.compare.b'), b, onB)}
      </div>
      {!comparing ? <p className="text-sm text-muted">{t('history.compare.pick')}</p> : null}
      {failed ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('history.compare.failed')}
        </p>
      ) : null}
      {comparing && diff ? (
        <>
          <p className="text-xs text-muted">{t('history.compare.legend')}</p>
          <ol className="flex flex-col gap-2">
            {diff.map((scene, index) => (
              <li key={index} className="rounded-md border border-border bg-surface p-3">
                <p className="mb-1 flex flex-wrap items-center gap-2 text-sm">
                  <span className="rounded-md border border-border px-2 py-0.5 text-xs text-muted">
                    {knownOr(`history.compare.status.${scene.status}`, scene.status)}
                  </span>
                  <span className="font-medium">
                    {t('history.compare.scene').replace(
                      '{position}',
                      String((scene.after_position ?? scene.before_position ?? 0) + 1),
                    )}
                  </span>
                </p>
                {scene.status === 'edited' ? <WordChanges words={scene.words} /> : null}
              </li>
            ))}
          </ol>
        </>
      ) : null}
    </section>
  );
}

interface RenderLogsProps {
  projectId: string;
  productionId: string;
  renderId: string;
  label: string;
}

/** Painel recolhível com os eventos dos jobs do render (F3-T04, passo 4). */
function RenderLogs({ projectId, productionId, renderId, label }: RenderLogsProps) {
  const [open, setOpen] = useState(false);
  const logs = api.useQuery(
    'get',
    RENDER_LOGS_PATH,
    {
      params: {
        path: { project_id: projectId, production_id: productionId, render_id: renderId },
      },
    },
    { enabled: open && projectId !== '' && productionId !== '' },
  );
  const panelId = `render-logs-${renderId}`;

  return (
    <div className="flex w-full flex-col gap-2">
      <Button
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={`${open ? t('history.logs.hide') : t('history.logs.show')}: ${label}`}
        onClick={() => {
          setOpen((value) => !value);
        }}
        className="w-fit"
      >
        {open ? t('history.logs.hide') : t('history.logs.show')}
      </Button>
      {open ? (
        <div id={panelId} className="flex flex-col gap-1 rounded-md border border-border p-2">
          {logs.isPending ? <Skeleton rows={2} label={t('history.logs.loading')} /> : null}
          {logs.isError ? (
            <QueryError message={t('history.logs.failed')} onRetry={() => void logs.refetch()} />
          ) : null}
          {logs.data && logs.data.length === 0 ? (
            <p className="text-sm text-muted">{t('history.logs.empty')}</p>
          ) : null}
          {logs.data && logs.data.length > 0 ? (
            <ol className="flex flex-col gap-1 font-mono text-xs">
              {logs.data.map((line, index) => (
                <li key={index} className="flex flex-wrap gap-2">
                  <time dateTime={line.at} className="text-muted">
                    {new Date(line.at).toLocaleTimeString('pt-BR')}
                  </time>
                  <span className="uppercase">
                    {knownOr(`history.logs.level.${line.level}`, line.level)}
                  </span>
                  <span className="text-muted">
                    {t('history.logs.job')
                      .replace('{type}', line.job_type)
                      .replace('{status}', line.job_status)}
                  </span>
                  <span className="break-all">{line.message}</span>
                </li>
              ))}
            </ol>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

/** Versões do editor de timeline (congeladas pelo autosave); restaurar cria uma versão nova. */
function EditorVersions({ projectId, productionId }: { projectId: string; productionId: string }) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const [target, setTarget] = useState<number | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const path = { project_id: projectId, production_id: productionId };
  const enabled = projectId !== '' && productionId !== '';
  const draft = api.useQuery('get', TIMELINE_PATH, { params: { path } }, { enabled });
  const restore = api.useMutation('post', TIMELINE_RESTORE_PATH, {
    onSuccess: () => {
      toast.show(t('history.editor.restored'), 'success');
      setTarget(null);
      void queryClient.invalidateQueries({ queryKey: ['get', TIMELINE_PATH] });
      void queryClient.invalidateQueries({ queryKey: ['get', TIMELINE_VERSIONS_PATH] });
      void queryClient.invalidateQueries({ queryKey: ['get', HISTORY_PATH] });
    },
    onError: (error) => {
      setTarget(null);
      setFailure(errorTitle(error));
      // A versão do editor pode ter mudado: recarrega para a próxima tentativa.
      void queryClient.invalidateQueries({ queryKey: ['get', TIMELINE_PATH] });
    },
  });
  const versions = api.useQuery(
    'get',
    TIMELINE_VERSIONS_PATH,
    { params: { path: { project_id: projectId, production_id: productionId } } },
    { enabled: projectId !== '' && productionId !== '' },
  );
  if (versions.isPending) return <Skeleton rows={1} label={t('history.editor.loading')} />;
  if (versions.isError || versions.data.length === 0) return null;
  return (
    <section aria-labelledby="editor-versions-title" className="flex flex-col gap-2">
      <h3 id="editor-versions-title" className="font-medium">
        {t('history.editor.title')}
      </h3>
      <p className="text-xs text-muted">{t('history.editor.hint')}</p>
      {failure ? (
        <p role="alert" className="text-sm text-danger-fg">
          {failure}
        </p>
      ) : null}
      <ol className="flex flex-col gap-2">
        {[...versions.data]
          .sort((x, y) => y.version - x.version)
          .map((item) => (
            <li
              key={item.version}
              className="flex flex-wrap items-center gap-3 rounded-md border border-border bg-surface p-3"
            >
              <span aria-hidden="true" className="w-5 text-center">
                ✂
              </span>
              <span className="flex-1">
                {t('history.editor.version').replace('{version}', String(item.version))}
              </span>
              {item.is_current ? (
                <span className="rounded-md border border-accent px-2 py-0.5 text-xs text-text">
                  {t('history.editor.current')}
                </span>
              ) : null}
              <time dateTime={item.created_at} className="text-sm text-muted">
                {new Date(item.created_at).toLocaleString('pt-BR')}
              </time>
              {item.is_current ? null : (
                <Button
                  disabled={restore.isPending || draft.data === undefined}
                  aria-label={t('history.editor.restoreAria').replace(
                    '{version}',
                    String(item.version),
                  )}
                  onClick={() => {
                    setTarget(item.version);
                  }}
                >
                  {t('history.restore')}
                </Button>
              )}
            </li>
          ))}
      </ol>
      <ConfirmDialog
        open={target !== null}
        title={t('history.restore.title')}
        description={t('history.restore.description')}
        confirmLabel={t('history.restore.confirm')}
        onCancel={() => {
          setTarget(null);
        }}
        onConfirm={() => {
          if (target === null || draft.data === undefined) return;
          setFailure(null);
          restore.mutate({
            params: { path: { ...path, version: target } },
            body: { base_version: draft.data.version },
          });
        }}
      />
    </section>
  );
}
