// Backup (F2-T08, passo 6): criar, listar e restaurar. A restauração só existe no desktop.
import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';

import { api } from '@/api/client';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { QueryError } from '@/components/QueryError';
import { formatBytes } from '@/lib/format';
import { t } from '@/lib/i18n';
import { problemMessage } from '@/lib/problem';

const LIST_PATH = '/api/v1/system/backups';
const CREATE_PATH = '/api/v1/system/backup';

type Scope = 'data' | 'full';
type RestoreStep = 'idle' | 'warn' | 'typed';

/** Ponte do desktop (preload). Só existe no aplicativo Electron; a restauração chega no passo 5. */
interface DesktopBackup {
  restoreBackup(): Promise<{ ok: boolean }>;
}

function desktopBackup(): DesktopBackup | undefined {
  const bridge = (window as unknown as { autochannel?: Partial<DesktopBackup> }).autochannel;
  return typeof bridge?.restoreBackup === 'function' ? (bridge as DesktopBackup) : undefined;
}

const POLL_MS = 3000;
const GIVE_UP_MS = 120_000;

interface Feedback {
  text: string;
  error: boolean;
}

export function BackupPage({ pollMs = POLL_MS }: { pollMs?: number }) {
  const queryClient = useQueryClient();
  const [scope, setScope] = useState<Scope>('data');
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [restoreStep, setRestoreStep] = useState<RestoreStep>('idle');
  // Nome do backup mais recente quando o pedido foi enviado ('' = lista vazia). O backup roda em
  // segundo plano (202): enquanto o mais recente da lista for esse, ele ainda não terminou.
  const [waitingAfter, setWaitingAfter] = useState<string | null>(null);
  const isWaiting = (newest: string | undefined): boolean =>
    waitingAfter !== null && (newest ?? '') === waitingAfter;
  const list = api.useQuery(
    'get',
    LIST_PATH,
    {},
    {
      retry: false,
      refetchInterval: (query) => (isWaiting(query.state.data?.[0]?.name) ? pollMs : false),
    },
  );
  const waiting = isWaiting(list.data?.[0]?.name);
  const create = api.useMutation('post', CREATE_PATH, {
    onSuccess: () => {
      setFeedback(null);
      setWaitingAfter(list.data?.[0]?.name ?? '');
    },
    onError: (error) => {
      const cause = problemMessage(error);
      setFeedback({
        text: `${t('backup.error')}${cause ? ` ${t('backup.error.reason')} ${cause}.` : ''} ${t('backup.error.hint')}`,
        error: true,
      });
    },
  });
  const bridge = desktopBackup();

  // Mensagem de quem pediu o backup: "enfileirado" enquanto espera e "concluído" quando aparece.
  const shown: Feedback | null =
    feedback ??
    (waitingAfter === null
      ? null
      : { text: waiting ? t('backup.creating') : t('backup.done'), error: false });

  // Não consulta para sempre se o backup travar ou falhar em segundo plano.
  useEffect(() => {
    if (!waiting) return undefined;
    const timer = setTimeout(() => {
      setWaitingAfter(null);
      setFeedback({ text: t('backup.slow'), error: true });
    }, GIVE_UP_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [waiting]);

  async function runRestore(restore: DesktopBackup): Promise<void> {
    try {
      const result = await restore.restoreBackup();
      if (result.ok) {
        setFeedback({ text: t('backup.restore.done'), error: false });
        // Os dados são outros: nada do cache anterior vale mais.
        void queryClient.invalidateQueries();
      } else {
        setFeedback({ text: t('backup.restore.failed'), error: true });
      }
    } catch {
      setFeedback({ text: t('backup.restore.failed'), error: true });
    }
  }

  return (
    <section aria-labelledby="backup-title" className="flex max-w-3xl flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h2 id="backup-title" className="text-lg font-medium text-text">
          {t('backup.title')}
        </h2>
        <p className="text-muted">{t('backup.intro')}</p>
      </div>

      <form
        className="flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          setFeedback(null);
          setWaitingAfter(null);
          create.mutate({ body: { scope } });
        }}
      >
        <fieldset className="flex flex-col gap-2">
          <legend className="text-sm font-medium text-text">{t('backup.scope.legend')}</legend>
          <label className="flex items-start gap-2">
            <input
              type="radio"
              name="backup-scope"
              value="data"
              checked={scope === 'data'}
              onChange={() => {
                setScope('data');
              }}
            />
            <span>
              <span className="block text-text">{t('backup.scope.data.label')}</span>
              <span className="block text-sm text-muted">{t('backup.scope.data.hint')}</span>
            </span>
          </label>
          <label className="flex items-start gap-2">
            <input
              type="radio"
              name="backup-scope"
              value="full"
              checked={scope === 'full'}
              onChange={() => {
                setScope('full');
              }}
            />
            <span>
              <span className="block text-text">{t('backup.scope.full.label')}</span>
              <span className="block text-sm text-muted">{t('backup.scope.full.hint')}</span>
            </span>
          </label>
        </fieldset>
        <div>
          <button
            type="submit"
            disabled={create.isPending || waiting}
            className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-on-accent disabled:opacity-50"
          >
            {t('backup.create')}
          </button>
        </div>
      </form>

      {shown !== null &&
        (shown.error ? (
          <p role="alert" className="text-sm text-danger-fg">
            {shown.text}
          </p>
        ) : (
          <p role="status" className="text-sm text-text">
            {shown.text}
          </p>
        ))}

      <div className="flex flex-col gap-2">
        <h3 className="text-base font-medium text-text">{t('backup.list.title')}</h3>
        {list.isLoading && (
          <p role="status" className="text-muted">
            {t('backup.list.loading')}
          </p>
        )}
        {list.isError && (
          <QueryError
            message={t('backup.list.error')}
            onRetry={() => {
              void list.refetch();
            }}
          />
        )}
        {list.data !== undefined && list.data.length === 0 && (
          <p className="text-muted">{t('backup.list.empty')}</p>
        )}
        {list.data !== undefined && list.data.length > 0 && (
          <table className="w-full text-sm">
            <thead className="text-left text-muted">
              <tr>
                <th scope="col" className="py-1 font-normal">
                  {t('backup.list.name')}
                </th>
                <th scope="col" className="py-1 font-normal">
                  {t('backup.list.size')}
                </th>
                <th scope="col" className="py-1 font-normal">
                  {t('backup.list.date')}
                </th>
              </tr>
            </thead>
            <tbody>
              {list.data.map((item) => (
                <tr key={item.name} className="border-t border-border">
                  <td className="py-1 text-text">{item.name}</td>
                  <td className="py-1 text-text">{formatBytes(item.size_bytes)}</td>
                  <td className="py-1 text-text">
                    {new Date(item.created_at).toLocaleString('pt-BR')}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="flex flex-col gap-2">
        <h3 className="text-base font-medium text-text">{t('backup.restore.title')}</h3>
        <div>
          <button
            type="button"
            disabled={!bridge}
            aria-describedby={bridge ? undefined : 'backup-restore-desktop-only'}
            onClick={() => {
              setRestoreStep('warn');
            }}
            className="rounded-md border border-border px-4 py-2 text-sm text-text disabled:opacity-50"
          >
            {t('backup.restore.button')}
          </button>
        </div>
        {!bridge && (
          <p id="backup-restore-desktop-only" className="text-sm text-muted">
            {t('backup.restore.desktopOnly')}
          </p>
        )}
      </div>

      <ConfirmDialog
        open={restoreStep === 'warn'}
        title={t('backup.restore.title')}
        description={t('backup.restore.warning')}
        confirmLabel={t('backup.restore.continue')}
        danger
        onConfirm={() => {
          setRestoreStep('typed');
        }}
        onCancel={() => {
          setRestoreStep('idle');
        }}
      />
      <ConfirmDialog
        open={restoreStep === 'typed'}
        title={t('backup.restore.title')}
        description={t('backup.restore.typeHint')}
        confirmLabel={t('backup.restore.confirm')}
        requireText={t('backup.restore.confirmText')}
        danger
        onConfirm={() => {
          setRestoreStep('idle');
          if (bridge) void runRestore(bridge);
        }}
        onCancel={() => {
          setRestoreStep('idle');
        }}
      />
    </section>
  );
}
