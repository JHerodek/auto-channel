import { useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';

import { api } from '@/api/client';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { DataTable } from '@/components/DataTable';
import type { Column } from '@/components/DataTable';
import { EmptyState } from '@/components/EmptyState';

import { AccountsPanel } from './AccountsPanel';
import type { AccountRow } from './AccountsPanel';

/** Tela Publicações (F5-T11, rota /p/:slug/distribution): status, cota e ações por publicação. */
export interface PublicationRow {
  id: string;
  production_title: string;
  platform: string;
  format: string;
  status: string;
  scheduled_at: string | null;
  url: string | null;
  last_error: string | null;
  quota_units_used: number;
}

const PLATFORM_NAME: Record<string, string> = {
  youtube: 'YouTube',
  tiktok: 'TikTok',
  instagram: 'Instagram',
  facebook: 'Facebook',
  x: 'X',
};

const STATUS_LABEL: Record<string, string> = {
  queued: '○ Na fila',
  uploading: '◐ Enviando',
  scheduled_remote: '◷ Agendada na rede',
  private_unaudited: '⚠ Privada até a auditoria',
  uploaded: '✓ Publicada',
  failed: '✕ Falhou',
  cancelled: '■ Cancelada',
};

const CANCELLABLE = ['queued', 'scheduled_remote'];

export default function PublicationsPage() {
  const { slug = '' } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const platform = searchParams.get('platform') ?? '';
  const status = searchParams.get('status') ?? '';
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const projectId = projects.data?.items.find((item) => item.slug === slug)?.id ?? '';

  const publications = api.useQuery(
    'get',
    '/api/v1/projects/{project_id}/publications',
    {
      params: {
        path: { project_id: projectId },
        query: { limit: 50, ...(platform ? { platform } : {}), ...(status ? { status } : {}) },
      },
    },
    { enabled: projectId !== '' },
  );
  const platforms = api.useQuery(
    'get',
    '/api/v1/projects/{project_id}/platforms',
    { params: { path: { project_id: projectId } } },
    { enabled: projectId !== '' },
  );
  const cancel = api.useMutation(
    'post',
    '/api/v1/projects/{project_id}/publications/{publication_id}/actions/cancel',
  );
  const retry = api.useMutation(
    'post',
    '/api/v1/projects/{project_id}/publications/{publication_id}/actions/retry',
  );

  const [toCancel, setToCancel] = useState<PublicationRow | null>(null);
  const rows = (publications.data?.items ?? []) as PublicationRow[];
  const accounts = (platforms.data ?? []) as unknown as AccountRow[];

  function setFilter(key: 'platform' | 'status', value: string) {
    const next = new URLSearchParams(searchParams);
    if (value) next.set(key, value);
    else next.delete(key);
    setSearchParams(next);
  }

  const columns: Column<PublicationRow>[] = [
    { key: 'production', header: 'Produção', render: (row) => row.production_title },
    {
      key: 'platform',
      header: 'Plataforma',
      render: (row) => PLATFORM_NAME[row.platform] ?? row.platform,
    },
    { key: 'format', header: 'Formato', render: (row) => row.format },
    {
      key: 'status',
      header: 'Status',
      render: (row) => STATUS_LABEL[row.status] ?? row.status,
    },
    {
      key: 'link',
      header: 'Link',
      render: (row) =>
        row.url ? (
          <a href={row.url} rel="noopener noreferrer" target="_blank">
            Abrir
          </a>
        ) : (
          '—'
        ),
    },
    {
      key: 'error',
      header: 'Erro',
      // Texto da UI, nunca o detalhe cru da rede.
      render: (row) => row.last_error ?? '',
    },
    {
      key: 'actions',
      header: 'Ações',
      render: (row) => (
        <div className="flex gap-2">
          <button
            type="button"
            className="btn"
            disabled={!CANCELLABLE.includes(row.status)}
            title={
              CANCELLABLE.includes(row.status)
                ? undefined
                : 'Só dá para cancelar publicações na fila'
            }
            onClick={() => {
              setToCancel(row);
            }}
          >
            Cancelar
          </button>
          <button
            type="button"
            className="btn"
            disabled={row.status !== 'failed'}
            title={row.status === 'failed' ? undefined : 'Só dá para tentar de novo quando falhou'}
            onClick={() => {
              retry.mutate(
                { params: { path: { project_id: projectId, publication_id: row.id } } },
                {
                  onSuccess: () => void publications.refetch(),
                },
              );
            }}
          >
            Tentar de novo
          </button>
        </div>
      ),
    },
  ];

  return (
    <section className="space-y-6">
      <h1 className="text-xl font-semibold">Publicações</h1>
      <AccountsPanel accounts={accounts} />

      <div className="flex flex-wrap gap-3" role="group" aria-label="Filtros">
        <label className="flex items-center gap-2 text-sm">
          Plataforma
          <select
            className="input"
            value={platform}
            onChange={(event) => {
              setFilter('platform', event.target.value);
            }}
          >
            <option value="">Todas</option>
            {Object.entries(PLATFORM_NAME).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-2 text-sm">
          Status
          <select
            className="input"
            value={status}
            onChange={(event) => {
              setFilter('status', event.target.value);
            }}
          >
            <option value="">Todos</option>
            {Object.entries(STATUS_LABEL).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>

      <DataTable
        label="Publicações"
        columns={columns}
        rows={rows}
        rowKey={(row) => row.id}
        emptyState={
          <EmptyState
            title="Nenhuma publicação ainda"
            description="Publique a partir da Esteira, quando uma produção estiver aprovada."
            action={{
              label: 'Ir para a Esteira',
              onClick: () => void navigate(`/p/${slug}/pipeline`),
            }}
          />
        }
      />

      <ConfirmDialog
        open={toCancel !== null}
        title="Cancelar publicação?"
        description={`A publicação de "${toCancel?.production_title ?? ''}" em ${PLATFORM_NAME[toCancel?.platform ?? ''] ?? ''} não será enviada.`}
        confirmLabel="Cancelar publicação"
        danger
        onCancel={() => {
          setToCancel(null);
        }}
        onConfirm={() => {
          if (toCancel) {
            cancel.mutate(
              { params: { path: { project_id: projectId, publication_id: toCancel.id } } },
              { onSuccess: () => void publications.refetch() },
            );
          }
          setToCancel(null);
        }}
      />
    </section>
  );
}
