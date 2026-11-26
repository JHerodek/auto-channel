import { useState } from 'react';

import { api } from '@/api/client';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { DataTable } from '@/components/DataTable';
import type { Column } from '@/components/DataTable';
import { t } from '@/lib/i18n';

import { CreateAgentDialog } from './CreateAgentDialog';

/**
 * Atualização por `refetchInterval`: o SSE do backend só publica `job.updated`, não há evento de
 * agente. Quando o backend publicar `agent.updated`, troque por invalidação via `useEventStream`.
 */
const REFRESH_MS = 15_000;

type AgentStatus = 'online' | 'offline' | 'revoked';

type AgentRow = {
  id: string;
  name: string;
  os: string | null;
  gpu: string | null;
  version: string | null;
  slots: number;
  last_seen_at: string | null;
  status: string;
};

const STATUS_STYLE: Record<AgentStatus, { icon: string; color: string }> = {
  online: { icon: '●', color: 'text-success-fg' },
  offline: { icon: '○', color: 'text-muted' },
  revoked: { icon: '■', color: 'text-danger-fg' },
};

function isAgentStatus(value: string): value is AgentStatus {
  return value in STATUS_STYLE;
}

/** Situação com ícone e texto: nunca só cor (FRONTEND §10). */
function AgentStatusBadge({ status }: { status: string }) {
  if (!isAgentStatus(status)) return <span>{status}</span>;
  const style = STATUS_STYLE[status];
  return (
    <span className={`inline-flex items-center gap-1 text-sm font-medium ${style.color}`}>
      <span aria-hidden="true">{style.icon}</span>
      <span>{t(`agents.status.${status}`)}</span>
    </span>
  );
}

/** "há 3 minutos", em pt-BR, a partir do último batimento. */
function seenAgo(iso: string | null, now: number): string {
  if (!iso) return t('agents.seen.never');
  const seconds = Math.max(0, Math.round((now - Date.parse(iso)) / 1000));
  const formatter = new Intl.RelativeTimeFormat('pt-BR', { numeric: 'auto' });
  if (seconds < 60) return formatter.format(-seconds, 'second');
  if (seconds < 3600) return formatter.format(-Math.round(seconds / 60), 'minute');
  return formatter.format(-Math.round(seconds / 3600), 'hour');
}

/** Aba Agentes da Fila (só no perfil `hybrid`, F6-T01b). */
export function AgentsPanel() {
  const [creating, setCreating] = useState(false);
  const [revokeTarget, setRevokeTarget] = useState<AgentRow | null>(null);
  const agents = api.useQuery('get', '/api/v1/agents', {}, { refetchInterval: REFRESH_MS });
  const revoke = api.useMutation('post', '/api/v1/agents/{agent_id}/actions/revoke', {
    onSuccess: () => {
      setRevokeTarget(null);
      void agents.refetch();
    },
  });
  const rows = (agents.data ?? []) as AgentRow[];
  // Horário da última consulta (do cache): mantém o render puro e atualiza a cada 15 s.
  const now = agents.dataUpdatedAt;

  const columns: Column<AgentRow>[] = [
    { key: 'name', header: t('agents.col.name'), render: (row) => row.name },
    { key: 'os', header: t('agents.col.os'), render: (row) => row.os ?? t('agents.value.none') },
    { key: 'gpu', header: t('agents.col.gpu'), render: (row) => row.gpu ?? t('agents.value.none') },
    {
      key: 'version',
      header: t('agents.col.version'),
      render: (row) => row.version ?? t('agents.value.none'),
    },
    { key: 'slots', header: t('agents.col.slots'), render: (row) => String(row.slots) },
    {
      key: 'status',
      header: t('agents.col.status'),
      render: (row) => <AgentStatusBadge status={row.status} />,
    },
    {
      key: 'seen',
      header: t('agents.col.seen'),
      render: (row) => seenAgo(row.last_seen_at, now),
    },
    {
      key: 'actions',
      header: t('agents.col.actions'),
      render: (row) =>
        row.status === 'revoked' ? null : (
          <button
            type="button"
            onClick={() => {
              setRevokeTarget(row);
            }}
            aria-label={`${t('agents.revoke')} ${row.name}`}
            className="rounded-[var(--radius-control)] border border-border px-2 py-1 text-sm"
          >
            {t('agents.revoke')}
          </button>
        ),
    },
  ];

  return (
    <section aria-labelledby="agents-title" className="space-y-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="agents-title" className="text-lg font-semibold">
            {t('agents.title')}
          </h2>
          <p className="text-sm text-muted">{t('agents.description')}</p>
          <p className="text-xs text-muted">{t('agents.limitation')}</p>
        </div>
        <button
          type="button"
          onClick={() => {
            setCreating(true);
          }}
          className="rounded-[var(--radius-control)] bg-accent px-3 py-1.5 text-sm text-white"
        >
          {t('agents.new')}
        </button>
      </header>

      {agents.isError ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('agents.loadError')}
        </p>
      ) : null}

      <DataTable
        columns={columns}
        rows={rows}
        rowKey={(row) => row.id}
        label={t('agents.table.caption')}
        emptyState={<p className="text-sm text-muted">{t('agents.empty')}</p>}
      />

      {creating ? (
        <CreateAgentDialog
          onClose={() => {
            setCreating(false);
            void agents.refetch();
          }}
        />
      ) : null}

      <ConfirmDialog
        open={revokeTarget !== null}
        title={t('agents.revokeTitle')}
        description={(revokeTarget ? t('agents.revokeDescription') : '').replace(
          '{name}',
          revokeTarget?.name ?? '',
        )}
        confirmLabel={t('agents.revokeConfirm')}
        danger
        onCancel={() => {
          setRevokeTarget(null);
        }}
        onConfirm={() => {
          if (!revokeTarget) return;
          revoke.mutate({ params: { path: { agent_id: revokeTarget.id } } });
        }}
      />
      {revoke.isError ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('agents.revokeError')}
        </p>
      ) : null}
    </section>
  );
}
