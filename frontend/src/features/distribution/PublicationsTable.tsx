// Tabela de publicações (F5-T11, passo 2): uma linha por publicação, com status em texto e ações.
import type { ReactNode } from 'react';

import type { components } from '@/api/schema';
import type { Column } from '@/components/DataTable';
import { DataTable } from '@/components/DataTable';
import { t } from '@/lib/i18n';

import { PublicationActions } from './PublicationActions';
import { formatDateTime, platformBadge, platformName } from './shared';

export type PublicationRow = components['schemas']['PublicationRowOut'];

const PUB_STATUS_ICON: Record<string, string> = {
  queued: '○',
  uploading: '◐',
  scheduled_remote: '◷',
  private_unaudited: '◌',
  uploaded: '✓',
  failed: '✕',
};

/** Status da publicação: ícone e texto (nunca só cor). */
function PublicationStatus({ status }: { status: string }) {
  const color =
    status === 'failed'
      ? 'text-danger-fg'
      : status === 'uploaded'
        ? 'text-success-fg'
        : 'text-muted';
  return (
    <span className={`inline-flex items-center gap-1 text-sm font-medium ${color}`}>
      <span aria-hidden="true">{PUB_STATUS_ICON[status] ?? '•'}</span>
      <span>{t(`distribution.pubStatus.${status}`)}</span>
    </span>
  );
}

export function PublicationsTable({
  rows,
  projectId,
  timeZone,
  emptyState,
}: {
  rows: PublicationRow[];
  projectId: string;
  timeZone: string;
  emptyState: ReactNode;
}) {
  const columns: Column<PublicationRow>[] = [
    {
      key: 'production',
      header: t('distribution.col.production'),
      render: (row) => row.title,
    },
    {
      key: 'platform',
      header: t('distribution.col.platform'),
      render: (row) => (
        <span className="inline-flex items-center gap-2">
          <span aria-hidden="true" className="rounded bg-surface-2 px-1 font-mono text-xs">
            {platformBadge(row.platform)}
          </span>
          <span>{platformName(row.platform)}</span>
        </span>
      ),
    },
    { key: 'format', header: t('distribution.col.format'), render: (row) => row.format },
    {
      key: 'status',
      header: t('distribution.col.status'),
      render: (row) => <PublicationStatus status={row.status} />,
    },
    {
      key: 'scheduled_at',
      header: t('distribution.col.scheduledAt'),
      render: (row) =>
        row.scheduled_at ? formatDateTime(row.scheduled_at, timeZone) : t('distribution.noTime'),
    },
    {
      key: 'link',
      header: t('distribution.col.link'),
      render: (row) =>
        row.url ? (
          <a
            href={row.url}
            target="_blank"
            rel="noopener noreferrer"
            className="text-accent-fg underline focus-visible:outline focus-visible:outline-2"
          >
            {t('distribution.openLink')}
          </a>
        ) : (
          <span className="text-muted">{t('distribution.noLink')}</span>
        ),
    },
    {
      key: 'error',
      header: t('distribution.col.error'),
      // Mostra o motivo guardado (sem segredos), nunca o detalhe bruto da resposta.
      render: (row) =>
        row.last_error ? <span className="text-danger-fg">{row.last_error}</span> : null,
    },
    {
      key: 'actions',
      header: t('distribution.col.actions'),
      render: (row) => <PublicationActions publication={row} projectId={projectId} />,
    },
  ];

  return (
    <DataTable
      columns={columns}
      rows={rows}
      rowKey={(row) => row.id}
      emptyState={emptyState}
      label={t('distribution.tableLabel')}
    />
  );
}
