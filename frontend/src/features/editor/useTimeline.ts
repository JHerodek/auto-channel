// Estado da timeline no cliente (F3-T15a, passo 1; F3-T16a, passo 3). O servidor é a verdade:
// não há cópia local editável. Cada operação manda `base_version` e, na resposta, o documento
// devolvido substitui o do cache. As operações entram numa fila (nenhuma é descartada em
// silêncio) e cada uma usa a versão mais recente. Erro (409 `timeline.stale`, 422 …) não mexe
// no documento: vira mensagem e aviso. No 409 o documento é recarregado antes da próxima operação.
import { useQueryClient } from '@tanstack/react-query';
import { useMemo, useRef, useState } from 'react';

import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { useToast } from '@/components/Toaster';
import { t } from '@/lib/i18n';
import { problemMessage } from '@/lib/problem';

import { parseDoc, type TimelineDoc } from './types';
import type { TimelineOp } from './ops';

const TIMELINE = '/api/v1/projects/{project_id}/productions/{production_id}/timeline';
const OPS = `${TIMELINE}/ops`;
const UNDO = `${TIMELINE}/actions/undo`;
const REDO = `${TIMELINE}/actions/redo`;
const MEDIA = `${TIMELINE}/media`;
const VERSIONS = `${TIMELINE}/versions`;
const DISMISS = `${TIMELINE}/actions/dismiss-conflicts`;
const APPLY_CONFLICT = `${TIMELINE}/actions/apply-conflict`;
const MEDIA_POLL_MS = 4000;

type Draft = components['schemas']['DraftOut'];

export interface TimelineState {
  doc: TimelineDoc | null;
  version: number | null;
  canUndo: boolean;
  canRedo: boolean;
  isLoading: boolean;
  isError: boolean;
  loadError: string | null;
  isSaving: boolean;
  errorMessage: string | null;
  /** Enfileira a operação; resolve `true` se o servidor a aceitou. */
  submit: (op: TimelineOp) => Promise<boolean>;
  /** Enfileira várias operações em ordem; para na primeira recusada. */
  submitAll: (ops: TimelineOp[]) => Promise<boolean>;
  dismissConflicts: () => void;
  applyConflict: (index: number) => void;
  undo: () => void;
  redo: () => void;
  refetch: () => void;
}

/** Motivo da recusa: o `detail` do problema (mais específico) ou o título. */
function reasonOf(error: unknown): string | null {
  const detail = (error as { detail?: unknown } | null)?.detail;
  if (typeof detail === 'string' && detail !== '') return detail;
  return problemMessage(error);
}

function errorCode(error: unknown): string | null {
  const code = (error as { code?: unknown } | null)?.code;
  return typeof code === 'string' ? code : null;
}

export function useTimeline(projectId: string, productionId: string): TimelineState {
  const queryClient = useQueryClient();
  const toast = useToast();
  const path = { project_id: projectId, production_id: productionId };
  const enabled = projectId !== '' && productionId !== '';
  const query = api.useQuery('get', TIMELINE, { params: { path } }, { enabled });
  const queryKey = api.queryOptions('get', TIMELINE, { params: { path } }).queryKey;

  const apply = api.useMutation('post', OPS);
  const undoMutation = api.useMutation('post', UNDO);
  const redoMutation = api.useMutation('post', REDO);
  const dismissMutation = api.useMutation('post', DISMISS);
  const conflictMutation = api.useMutation('post', APPLY_CONFLICT);

  const chain = useRef<Promise<unknown>>(Promise.resolve());
  const [pending, setPending] = useState(0);
  const [failure, setFailure] = useState<string | null>(null);

  /** Roda uma chamada ao servidor na fila, com a versão mais recente do cache. */
  function run(call: (baseVersion: number) => Promise<Draft>): Promise<boolean> {
    setPending((count) => count + 1);
    setFailure(null);
    const result = chain.current
      .then(async () => {
        const current = queryClient.getQueryData<Draft>(queryKey);
        if (current === undefined) return false;
        try {
          const draft = await call(current.version);
          queryClient.setQueryData(queryKey, draft);
          void queryClient.invalidateQueries({
            queryKey: api.queryOptions('get', VERSIONS, { params: { path } }).queryKey,
          });
          return true;
        } catch (error) {
          const stale = errorCode(error) === 'timeline.stale';
          const message = stale
            ? t('editor.error.stale')
            : (reasonOf(error) ?? t('editor.error.generic'));
          setFailure(message);
          toast.show(message, 'error');
          // O servidor é a verdade: depois de qualquer recusa o documento é conferido de novo.
          await queryClient.invalidateQueries({ queryKey });
          return false;
        }
      })
      .finally(() => {
        setPending((count) => count - 1);
      });
    chain.current = result;
    return result;
  }

  function submit(op: TimelineOp): Promise<boolean> {
    return run((version) =>
      apply.mutateAsync({ params: { path }, body: { base_version: version, op } }),
    );
  }

  async function submitAll(ops: TimelineOp[]): Promise<boolean> {
    for (const op of ops) {
      if (!(await submit(op))) return false;
    }
    return true;
  }

  const data = query.data;
  const doc = useMemo(() => (data ? parseDoc(data.document) : null), [data]);

  return {
    doc,
    version: data?.version ?? null,
    canUndo: data?.can_undo ?? false,
    canRedo: data?.can_redo ?? false,
    isLoading: enabled && query.isPending,
    isError: query.isError,
    loadError: query.isError ? (problemMessage(query.error) ?? t('editor.error.load')) : null,
    isSaving: pending > 0,
    errorMessage: failure,
    submit,
    submitAll,
    dismissConflicts: () => {
      void run((version) =>
        dismissMutation.mutateAsync({ params: { path }, body: { base_version: version } }),
      );
    },
    applyConflict: (index: number) => {
      void run((version) =>
        conflictMutation.mutateAsync({ params: { path }, body: { base_version: version, index } }),
      );
    },
    undo: () => {
      void run((version) =>
        undoMutation.mutateAsync({ params: { path }, body: { base_version: version } }),
      );
    },
    redo: () => {
      void run((version) =>
        redoMutation.mutateAsync({ params: { path }, body: { base_version: version } }),
      );
    },
    refetch: () => void query.refetch(),
  };
}

/** Versões salvas do rascunho (mais recente primeiro), para o indicador de salvamento. */
export function useTimelineVersions(projectId: string, productionId: string) {
  return api.useQuery(
    'get',
    VERSIONS,
    { params: { path: { project_id: projectId, production_id: productionId } } },
    { enabled: projectId !== '' && productionId !== '' },
  );
}

/** Estado da mídia da prévia (proxies, miniaturas, forma de onda). Repete enquanto houver pendências. */
export function useTimelineMedia(projectId: string, productionId: string) {
  return api.useQuery(
    'get',
    MEDIA,
    { params: { path: { project_id: projectId, production_id: productionId } } },
    {
      enabled: projectId !== '' && productionId !== '',
      refetchInterval: (query) => (query.state.data?.pending ? MEDIA_POLL_MS : false),
    },
  );
}
