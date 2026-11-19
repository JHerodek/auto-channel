// Backup (F2-T08, passo 6): criar, listar e restaurar. A restauração só existe no desktop.
import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api } from '@/api/client';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { formatBytes } from '@/features/settings/storage/StorageUsagePanel';
import { t } from '@/lib/i18n';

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

export function BackupPage() {
  const queryClient = useQueryClient();
  const [scope, setScope] = useState<Scope>('data');
  const [message, setMessage] = useState<string | null>(null);
  const [restoreStep, setRestoreStep] = useState<RestoreStep>('idle');
  const list = api.useQuery('get', LIST_PATH, {}, { retry: false });
  const create = api.useMutation('post', CREATE_PATH, {
    onSuccess: () => {
      setMessage(t('backup.creating'));
      void queryClient.invalidateQueries({ queryKey: ['get', LIST_PATH] });
    },
    onError: () => {
      setMessage(t('backup.error'));
    },
  });
  const bridge = desktopBackup();

  async function runRestore(restore: DesktopBackup): Promise<void> {
    try {
      const result = await restore.restoreBackup();
      setMessage(result.ok ? t('backup.restore.done') : t('backup.restore.failed'));
    } catch {
      setMessage(t('backup.restore.failed'));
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
          setMessage(null);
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
            disabled={create.isPending}
            className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-accent-fg disabled:opacity-50"
          >
            {t('backup.create')}
          </button>
        </div>
      </form>

      {message !== null && (
        <p role="status" className="text-sm text-text">
          {message}
        </p>
      )}

      <div className="flex flex-col gap-2">
        <h3 className="text-base font-medium text-text">{t('backup.list.title')}</h3>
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
            onClick={() => {
              setRestoreStep('warn');
            }}
            className="rounded-md border border-border px-4 py-2 text-sm text-text disabled:opacity-50"
          >
            {t('backup.restore.button')}
          </button>
        </div>
        {!bridge && <p className="text-sm text-muted">{t('backup.restore.desktopOnly')}</p>}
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
