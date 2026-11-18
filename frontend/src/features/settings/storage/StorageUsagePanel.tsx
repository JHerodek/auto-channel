// Painel de uso de disco (F1-T28, passo 5): barra da cota, tabela por projeto/tipo e limpeza de cache.
import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api } from '@/api/client';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { t } from '@/lib/i18n';

const USAGE_PATH = '/api/v1/storage/usage';
const CLEAN_PATH = '/api/v1/storage/actions/clean-cache';

const STATE_LABEL: Record<string, string> = {
  ok: 'storage.usage.state.ok',
  alert: 'storage.usage.state.alert',
  full: 'storage.usage.state.full',
};

/** Bytes em unidade legível (pt-BR). */
export function formatBytes(bytes: number): string {
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let value = bytes;
  let index = 0;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index += 1;
  }
  const digits = index === 0 ? 0 : 1;
  return `${value.toFixed(digits).replace('.', ',')} ${units[index] ?? 'B'}`;
}

export function StorageUsagePanel() {
  const queryClient = useQueryClient();
  const usage = api.useQuery('get', USAGE_PATH, {}, { retry: false });
  const preview = api.useMutation('post', CLEAN_PATH);
  const clean = api.useMutation('post', CLEAN_PATH, {
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['get', USAGE_PATH] }),
  });
  const [offer, setOffer] = useState<{ deleted: number; bytes: number } | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [freed, setFreed] = useState<number | null>(null);

  const data = usage.data;
  if (data === undefined) return <p className="text-muted">{t('storage.usage.loading')}</p>;
  const percent = Math.min(100, data.percent);

  return (
    <section aria-labelledby="usage-title" className="flex max-w-3xl flex-col gap-4">
      <h2 id="usage-title" className="text-lg font-medium text-text">
        {t('storage.usage.title')}
      </h2>
      <div className="flex flex-col gap-1">
        <div
          role="progressbar"
          aria-label={t('storage.usage.bar')}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(percent)}
          className="h-3 w-full overflow-hidden rounded-full bg-surface"
        >
          <div className="h-full bg-accent" style={{ width: `${String(percent)}%` }} />
        </div>
        <p className="text-sm text-text">
          {formatBytes(data.total_bytes)} de {formatBytes(data.quota_bytes)} (
          {data.percent.toFixed(1)}%) ·{' '}
          <span className="font-medium">
            {t(STATE_LABEL[data.state] ?? 'storage.usage.state.ok')}
          </span>
        </p>
      </div>

      <table className="w-full text-sm">
        <caption className="sr-only">{t('storage.usage.byProject')}</caption>
        <thead>
          <tr className="text-left text-muted">
            <th scope="col" className="py-1">
              {t('storage.usage.project')}
            </th>
            <th scope="col" className="py-1 text-right">
              {t('storage.usage.size')}
            </th>
          </tr>
        </thead>
        <tbody>
          {data.by_project.map((row) => (
            <tr key={row.project_id} className="border-t border-border">
              <td className="py-1 text-text">{row.name}</td>
              <td className="py-1 text-right text-text">{formatBytes(row.bytes)}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <table className="w-full text-sm">
        <caption className="sr-only">{t('storage.usage.byKind')}</caption>
        <thead>
          <tr className="text-left text-muted">
            <th scope="col" className="py-1">
              {t('storage.usage.kind')}
            </th>
            <th scope="col" className="py-1 text-right">
              {t('storage.usage.size')}
            </th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(data.by_kind).map(([kind, bytes]) => (
            <tr key={kind} className="border-t border-border">
              <td className="py-1 text-text">{kind}</td>
              <td className="py-1 text-right text-text">{formatBytes(bytes)}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          disabled={preview.isPending}
          onClick={() => {
            setFreed(null);
            preview.mutate(
              { params: { query: { dry_run: true } } },
              {
                onSuccess: (result) => {
                  setOffer({ deleted: result.deleted, bytes: result.bytes });
                  setConfirming(true);
                },
              },
            );
          }}
          className="rounded-md border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
        >
          {t('storage.usage.clean')}
        </button>
        {preview.isError || clean.isError ? (
          <p role="alert" className="text-sm text-danger-fg">
            {t('storage.usage.failed')}
          </p>
        ) : null}
        {freed !== null ? (
          <p role="status" className="text-sm text-muted">
            {t('storage.usage.cleaned')}: {formatBytes(freed)}
          </p>
        ) : null}
      </div>

      <ConfirmDialog
        open={confirming && offer !== null}
        title={t('storage.usage.confirmTitle')}
        description={`${t('storage.usage.confirmDescription')} ${String(offer?.deleted ?? 0)} · ${formatBytes(offer?.bytes ?? 0)}`}
        confirmLabel={t('storage.usage.confirmLabel')}
        danger
        onCancel={() => {
          setConfirming(false);
        }}
        onConfirm={() => {
          setConfirming(false);
          clean.mutate(
            { params: { query: { dry_run: false } } },
            {
              onSuccess: (result) => {
                setFreed(result.bytes);
              },
            },
          );
        }}
      />
    </section>
  );
}
