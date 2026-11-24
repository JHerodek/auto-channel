// Estado da timeline no cliente (F3-T15a, passo 1; F3-T16a, passo 3). O servidor é a verdade:
// não há cópia local editável. Cada operação manda `base_version`; na resposta, o documento é
// recarregado. Erro (409 `timeline.stale`, 422 …) não mexe no documento e vira mensagem.
import { useQueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';

import { parseDoc, type TimelineDoc } from './types';
import type { TimelineOp } from './ops';

const TIMELINE = '/api/v1/projects/{project_id}/productions/{production_id}/timeline';
const OPS = `${TIMELINE}/ops`;
const UNDO = `${TIMELINE}/actions/undo`;
const REDO = `${TIMELINE}/actions/redo`;
const MEDIA = `${TIMELINE}/media`;
const DISMISS = `${TIMELINE}/actions/dismiss-conflicts`;
const APPLY_CONFLICT = `${TIMELINE}/actions/apply-conflict`;
const MEDIA_POLL_MS = 4000;

export interface TimelineState {
  doc: TimelineDoc | null;
  version: number | null;
  canUndo: boolean;
  canRedo: boolean;
  isLoading: boolean;
  isError: boolean;
  isSaving: boolean;
  errorMessage: string | null;
  submit: (op: TimelineOp) => void;
  dismissConflicts: () => void;
  applyConflict: (index: number) => void;
  undo: () => void;
  redo: () => void;
  refetch: () => void;
}

/** Mensagem legível do problema da API (RFC 9457), ou uma genérica. */
export function problemMessage(error: unknown, fallback: string): string {
  if (typeof error === 'object' && error !== null) {
    const record = error as Record<string, unknown>;
    const detail = typeof record.detail === 'string' ? record.detail : null;
    const title = typeof record.title === 'string' ? record.title : null;
    return detail ?? title ?? fallback;
  }
  return fallback;
}

export function useTimeline(projectId: string, productionId: string): TimelineState {
  const queryClient = useQueryClient();
  const path = { project_id: projectId, production_id: productionId };
  const enabled = projectId !== '' && productionId !== '';
  const query = api.useQuery('get', TIMELINE, { params: { path } }, { enabled });
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['get', TIMELINE] });
  const apply = api.useMutation('post', OPS, { onSuccess: () => void invalidate() });
  const undo = api.useMutation('post', UNDO, { onSuccess: () => void invalidate() });
  const redo = api.useMutation('post', REDO, { onSuccess: () => void invalidate() });
  const dismiss = api.useMutation('post', DISMISS, { onSuccess: () => void invalidate() });
  const applyMutation = api.useMutation('post', APPLY_CONFLICT, {
    onSuccess: () => void invalidate(),
  });

  const version = query.data?.version ?? null;
  const busy = apply.isPending || undo.isPending || redo.isPending;

  function submit(op: TimelineOp): void {
    if (version === null || busy) return;
    apply.mutate({ params: { path }, body: { base_version: version, op } });
  }
  function doUndo(): void {
    if (version === null || busy) return;
    undo.mutate({ params: { path }, body: { base_version: version } });
  }
  function doRedo(): void {
    if (version === null || busy) return;
    redo.mutate({ params: { path }, body: { base_version: version } });
  }

  function applyConflict(index: number): void {
    if (version === null || busy) return;
    applyMutation.mutate({ params: { path }, body: { base_version: version, index } });
  }

  function dismissConflicts(): void {
    if (version === null || busy) return;
    dismiss.mutate({ params: { path }, body: { base_version: version } });
  }

  const failure = apply.error ?? undo.error ?? redo.error ?? dismiss.error ?? applyMutation.error;
  return {
    doc: query.data ? parseDoc(query.data.document) : null,
    version,
    canUndo: query.data?.can_undo ?? false,
    canRedo: query.data?.can_redo ?? false,
    isLoading: enabled && query.isPending,
    isError: query.isError,
    isSaving: busy,
    errorMessage: failure ? problemMessage(failure, 'Não foi possível aplicar a alteração.') : null,
    submit,
    dismissConflicts,
    applyConflict,
    undo: doUndo,
    redo: doRedo,
    refetch: () => void query.refetch(),
  };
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
