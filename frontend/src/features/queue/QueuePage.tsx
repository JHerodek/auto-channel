import { useSearchParams } from 'react-router-dom';

import { api } from '@/api/client';
import { DataTable } from '@/components/DataTable';
import type { Column } from '@/components/DataTable';
import { StatusBadge } from '@/components/StatusBadge';
import type { JobStatusName } from '@/components/StatusBadge';
import { useEventStream } from '@/hooks/useEventStream';
import { t } from '@/lib/i18n';

import { AgentsPanel } from './AgentsPanel';
import { BucketsPanel } from './BucketsPanel';
import { JobProgress } from './JobProgress';

/** Texto do catálogo para um valor técnico; sem tradução, mostra o valor como veio. */
function label(prefix: string, value: string): string {
  const key = `${prefix}.${value}`;
  const text = t(key);
  return text === key ? value : text;
}

const STATUSES: JobStatusName[] = ['queued', 'leased', 'succeeded', 'failed', 'dead'];
const CAPABILITIES = ['io', 'ffmpeg', 'gpu'] as const;
const BACKENDS = ['inline', 'agent', 'lambda'] as const;

type JobRow = {
  id: string;
  type: string;
  status: string;
  attempts: number;
  max_attempts: number;
  required_capability: string;
  backend: string | null;
  progress: number | null;
  progress_message: string | null;
  error: { code?: string } | null;
};

function asStatus(value: string): JobStatusName | null {
  return (STATUSES as string[]).includes(value) ? (value as JobStatusName) : null;
}

/** Tela da Fila (UI-UX `/queue`): filtros na URL, progresso e atualização por SSE. */
export default function QueuePage() {
  useEventStream();
  const [params, setParams] = useSearchParams();
  const status = params.get('status') ?? '';
  const capability = params.get('capability') ?? '';
  const backend = params.get('backend') ?? '';
  const tab = params.get('tab') === 'agents' ? 'agents' : 'jobs';
  const systemStatus = api.useQuery('get', '/api/v1/system/status');
  // Agentes só existem no perfil hybrid (ARQUITETURA §6): fora dele a aba nem aparece.
  const hybrid = systemStatus.data?.deploy_profile === 'hybrid';
  const showAgents = hybrid && tab === 'agents';

  const query: Record<string, string> = { limit: '50' };
  if (status) query.status = status;
  if (capability) query.capability = capability;
  if (backend) query.backend = backend;

  const jobs = api.useQuery('get', '/api/v1/jobs', { params: { query } });
  const testJob = api.useMutation('post', '/api/v1/system/test-job');
  const rows = (jobs.data?.items ?? []) as JobRow[];

  function setFilter(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next);
  }

  const columns: Column<JobRow>[] = [
    {
      key: 'type',
      header: t('queue.type'),
      render: (row) => <span className="font-mono">{row.type}</span>,
    },
    {
      key: 'status',
      header: t('queue.status'),
      render: (row) => {
        const known = asStatus(row.status);
        return known ? <StatusBadge status={known} /> : <span>{row.status}</span>;
      },
    },
    {
      key: 'capability',
      header: t('queue.capability'),
      render: (row) => label('queue.capabilityValue', row.required_capability),
    },
    {
      key: 'backend',
      header: t('queue.backend'),
      render: (row) => (row.backend ? label('queue.backendValue', row.backend) : '—'),
    },
    {
      key: 'attempts',
      header: t('queue.attempts'),
      render: (row) => `${String(row.attempts)}/${String(row.max_attempts)}`,
    },
    {
      key: 'progress',
      header: t('queue.progress'),
      render: (row) => <JobProgress value={row.progress} message={row.progress_message} />,
    },
    {
      key: 'error',
      header: t('queue.error'),
      render: (row) => row.error?.code ?? '—',
    },
  ];

  return (
    <div className="space-y-6 p-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-semibold">{t('queue.title')}</h1>
        {showAgents || testJob.isError ? null : (
          <button
            type="button"
            onClick={() => {
              testJob.mutate({ body: { count: 3, seconds: 2 } });
            }}
            className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm"
          >
            {t('queue.testJobs')}
          </button>
        )}
      </header>

      {hybrid ? (
        <div
          role="tablist"
          aria-label={t('queue.tabs')}
          className="flex gap-2 border-b border-border"
        >
          {(['jobs', 'agents'] as const).map((name) => (
            <button
              key={name}
              type="button"
              role="tab"
              aria-selected={(showAgents ? 'agents' : 'jobs') === name}
              onClick={() => {
                setFilter('tab', name === 'agents' ? 'agents' : '');
              }}
              className={`-mb-px border-b-2 px-3 py-2 text-sm ${
                (showAgents ? 'agents' : 'jobs') === name
                  ? 'border-accent font-semibold text-text'
                  : 'border-transparent text-muted'
              }`}
            >
              {t(`queue.tab.${name}`)}
            </button>
          ))}
        </div>
      ) : null}

      {showAgents ? (
        <AgentsPanel />
      ) : (
        <>
          <div className="flex flex-wrap gap-3 text-sm">
            <label className="flex items-center gap-2">
              <span>{t('queue.filterStatus')}</span>
              <select
                value={status}
                onChange={(event) => {
                  setFilter('status', event.target.value);
                }}
                className="rounded-[var(--radius-control)] border border-border bg-surface px-2 py-1"
              >
                <option value="">{t('queue.all')}</option>
                {STATUSES.map((value) => (
                  <option key={value} value={value}>
                    {t(`status.${value}`)}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex items-center gap-2">
              <span>{t('queue.filterCapability')}</span>
              <select
                value={capability}
                onChange={(event) => {
                  setFilter('capability', event.target.value);
                }}
                className="rounded-[var(--radius-control)] border border-border bg-surface px-2 py-1"
              >
                <option value="">{t('queue.all')}</option>
                {CAPABILITIES.map((value) => (
                  <option key={value} value={value}>
                    {label('queue.capabilityValue', value)}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex items-center gap-2">
              <span>{t('queue.filterBackend')}</span>
              <select
                value={backend}
                onChange={(event) => {
                  setFilter('backend', event.target.value);
                }}
                className="rounded-[var(--radius-control)] border border-border bg-surface px-2 py-1"
              >
                <option value="">{t('queue.all')}</option>
                {BACKENDS.map((value) => (
                  <option key={value} value={value}>
                    {label('queue.backendValue', value)}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
            <DataTable
              columns={columns}
              rows={rows}
              rowKey={(row) => row.id}
              label={t('table.caption.jobs')}
              emptyState={<p className="text-sm text-muted">{t('queue.empty')}</p>}
            />
            <BucketsPanel />
          </div>
        </>
      )}
    </div>
  );
}
