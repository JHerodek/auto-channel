// Ações de uma publicação (F5-T11, passo 4): cancelar e tentar de novo, com confirmação.
import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api } from '@/api/client';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { problemMessage } from '@/lib/problem';
import { t } from '@/lib/i18n';

import { CANCEL_PATH, PLATFORMS_PATH, PUBLICATIONS_PATH, RETRY_PATH } from './shared';
import type { PublicationRow } from './PublicationsTable';

type Action = 'cancel' | 'retry';

export function PublicationActions({
  publication,
  projectId,
}: {
  publication: PublicationRow;
  projectId: string;
}) {
  const queryClient = useQueryClient();
  const [pending, setPending] = useState<Action | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const cancel = api.useMutation('post', CANCEL_PATH);
  const retry = api.useMutation('post', RETRY_PATH);
  const busy = cancel.isPending || retry.isPending;

  const cancelAllowed = publication.status === 'queued';
  const retryAllowed = publication.status === 'failed';

  function run(action: Action) {
    const mutation = action === 'cancel' ? cancel : retry;
    mutation.mutate(
      {
        params: {
          path: { project_id: projectId, publication_id: publication.id },
        },
      },
      {
        onSuccess: () => {
          setPending(null);
          setMessage(null);
          void queryClient.invalidateQueries({ queryKey: ['get', PUBLICATIONS_PATH] });
          // Cancelar e tentar de novo mudam a cota da conta: o cartão precisa recarregar.
          void queryClient.invalidateQueries({ queryKey: ['get', PLATFORMS_PATH] });
        },
        onError: (error: unknown) => {
          setPending(null);
          setMessage(problemMessage(error) ?? t('distribution.action.error'));
        },
      },
    );
  }

  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          disabled={!cancelAllowed || busy}
          aria-describedby={cancelAllowed ? undefined : `cancel-reason-${publication.id}`}
          onClick={() => {
            setPending('cancel');
          }}
          className="rounded-[var(--radius-control)] border border-border px-2 py-1 text-xs text-text focus-visible:outline focus-visible:outline-2 disabled:opacity-50"
        >
          {t('distribution.action.cancel')}
        </button>
        <button
          type="button"
          disabled={!retryAllowed || busy}
          aria-describedby={retryAllowed ? undefined : `retry-reason-${publication.id}`}
          onClick={() => {
            setPending('retry');
          }}
          className="rounded-[var(--radius-control)] border border-border px-2 py-1 text-xs text-text focus-visible:outline focus-visible:outline-2 disabled:opacity-50"
        >
          {t('distribution.action.retry')}
        </button>
      </div>
      {!cancelAllowed ? (
        <p id={`cancel-reason-${publication.id}`} className="text-xs text-muted">
          {t('distribution.action.cancelUnavailable')}
        </p>
      ) : null}
      {!retryAllowed ? (
        <p id={`retry-reason-${publication.id}`} className="text-xs text-muted">
          {t('distribution.action.retryUnavailable')}
        </p>
      ) : null}
      {message ? (
        <p role="alert" className="text-xs text-danger-fg">
          {message}
        </p>
      ) : null}

      <ConfirmDialog
        open={pending === 'cancel'}
        title={t('distribution.action.cancelTitle')}
        description={t('distribution.action.cancelBody')}
        confirmLabel={t('distribution.action.cancelConfirm')}
        danger
        onConfirm={() => {
          run('cancel');
        }}
        onCancel={() => {
          setPending(null);
        }}
      />
      <ConfirmDialog
        open={pending === 'retry'}
        title={t('distribution.action.retryTitle')}
        description={t('distribution.action.retryBody')}
        confirmLabel={t('distribution.action.retryConfirm')}
        onConfirm={() => {
          run('retry');
        }}
        onCancel={() => {
          setPending(null);
        }}
      />
    </div>
  );
}
