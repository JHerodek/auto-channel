// Aba Monetização (F4-T07, rota /p/:slug/strategy/monetization): estágio frente ao YPP com aviso
// de estimativa, plano por regra e links de afiliado (aviso de divulgação obrigatório).
import { useState, type FormEvent } from 'react';
import { useParams } from 'react-router-dom';

import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { QueryError } from '@/components/QueryError';
import { t } from '@/lib/i18n';

const MONETIZATION_PATH = '/api/v1/projects/{project_id}/monetization';
const LINKS_PATH = `${MONETIZATION_PATH}/links`;
const COLLECT_PATH = `${MONETIZATION_PATH}/actions/collect`;

type MonetizationReport = components['schemas']['MonetizationOut'];
type LinkOut = components['schemas']['LinkOut'];

const NUMBER = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 1 });
const INTEGER = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 0 });

/** Substitui `{nome}` pelos valores do texto de i18n. */
export function fill(template: string, values: Record<string, string | number>): string {
  return Object.entries(values).reduce(
    (text, [name, value]) => text.replace(`{${name}}`, String(value)),
    template,
  );
}

function ProgressRow({
  label,
  percent,
  valueText,
}: {
  label: string;
  percent: number;
  valueText: string;
}) {
  const clamped = Math.max(0, Math.min(100, percent));
  return (
    <div className="flex flex-col gap-1">
      <div className="flex justify-between gap-2 text-sm">
        <span className="text-text">{label}</span>
        <span className="tabular-nums text-muted">{valueText}</span>
      </div>
      <div
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(clamped)}
        aria-valuetext={valueText}
        className="h-2 w-full overflow-hidden rounded-full bg-surface-2"
      >
        <div className="h-full bg-accent" style={{ width: String(clamped) + '%' }} />
      </div>
    </div>
  );
}

function StageSection({ data }: { data: MonetizationReport }) {
  const { thresholds, progress, subscribers, watch_hours_12m: hours } = data;
  if (progress === null) {
    return <p className="text-sm text-muted">{t('monetization.noData')}</p>;
  }
  const subsValue = subscribers ?? 0;
  const hoursValue = hours ?? 0;
  return (
    <div className="flex flex-col gap-4">
      <ProgressRow
        label={t('monetization.progress.subscribers')}
        percent={progress.pct_subscribers}
        valueText={fill(t('monetization.progress.value'), {
          percent: NUMBER.format(progress.pct_subscribers),
          value: INTEGER.format(subsValue),
          target: INTEGER.format(thresholds.subscribers),
        })}
      />
      <ProgressRow
        label={t('monetization.progress.hours')}
        percent={progress.pct_hours}
        valueText={fill(t('monetization.progress.value'), {
          percent: NUMBER.format(progress.pct_hours),
          value: NUMBER.format(hoursValue),
          target: INTEGER.format(thresholds.watch_hours_12m),
        })}
      />
      {progress.pct_shorts === null ? (
        <p className="text-sm text-muted">{t('monetization.progress.shortsNotCollected')}</p>
      ) : null}
      <p className="text-sm text-text">
        {progress.eligible_long
          ? t('monetization.eligible')
          : progress.eta_days === null
            ? t('monetization.etaNone')
            : fill(t('monetization.eta'), { days: INTEGER.format(progress.eta_days) })}
      </p>
    </div>
  );
}

function LinkForm({ projectId, onSaved }: { projectId: string; onSaved: () => void }) {
  const [name, setName] = useState('');
  const [url, setUrl] = useState('');
  const [network, setNetwork] = useState('');
  const [disclosure, setDisclosure] = useState('');
  const [failed, setFailed] = useState(false);
  const create = api.useMutation('post', LINKS_PATH);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFailed(false);
    create.mutate(
      {
        params: { path: { project_id: projectId } },
        body: { name, url, network, tags: [], disclosure_text: disclosure, is_active: true },
      },
      {
        onSuccess: () => {
          setName('');
          setUrl('');
          setNetwork('');
          setDisclosure('');
          onSaved();
        },
        onError: () => {
          setFailed(true);
        },
      },
    );
  }

  return (
    <form
      onSubmit={submit}
      className="flex flex-col gap-3"
      aria-label={t('monetization.links.add')}
    >
      <p className="text-xs text-muted">{t('monetization.links.hint')}</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="flex flex-col gap-1 text-sm text-text">
          {t('monetization.links.name')}
          <input
            required
            value={name}
            onChange={(event) => {
              setName(event.target.value);
            }}
            className="rounded-[var(--radius-control)] border border-border bg-surface px-3 py-2"
          />
        </label>
        <label className="flex flex-col gap-1 text-sm text-text">
          {t('monetization.links.url')}
          <input
            required
            type="url"
            value={url}
            onChange={(event) => {
              setUrl(event.target.value);
            }}
            className="rounded-[var(--radius-control)] border border-border bg-surface px-3 py-2"
          />
        </label>
        <label className="flex flex-col gap-1 text-sm text-text">
          {t('monetization.links.network')}
          <input
            value={network}
            onChange={(event) => {
              setNetwork(event.target.value);
            }}
            className="rounded-[var(--radius-control)] border border-border bg-surface px-3 py-2"
          />
        </label>
        <label className="flex flex-col gap-1 text-sm text-text">
          {t('monetization.links.disclosure')}
          <input
            required
            value={disclosure}
            onChange={(event) => {
              setDisclosure(event.target.value);
            }}
            className="rounded-[var(--radius-control)] border border-border bg-surface px-3 py-2"
          />
        </label>
      </div>
      <div>
        <button
          type="submit"
          disabled={create.isPending}
          className="rounded-[var(--radius-control)] border border-border px-3 py-1 text-text hover:bg-surface-2 disabled:opacity-50"
        >
          {t('monetization.links.save')}
        </button>
      </div>
      {failed ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('monetization.links.saveError')}
        </p>
      ) : null}
    </form>
  );
}

function LinksTable({ links }: { links: LinkOut[] }) {
  if (links.length === 0) {
    return <p className="text-sm text-muted">{t('monetization.links.empty')}</p>;
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="text-muted">
          <tr>
            <th scope="col" className="py-2 pr-3 font-medium">
              {t('monetization.links.col.name')}
            </th>
            <th scope="col" className="py-2 pr-3 font-medium">
              {t('monetization.links.col.network')}
            </th>
            <th scope="col" className="py-2 pr-3 font-medium">
              {t('monetization.links.col.disclosure')}
            </th>
            <th scope="col" className="py-2 pr-3 font-medium">
              {t('monetization.links.col.active')}
            </th>
          </tr>
        </thead>
        <tbody>
          {links.map((link) => (
            <tr key={link.id} className="border-t border-border">
              <th scope="row" className="py-2 pr-3 font-medium text-text">
                <a href={link.url} target="_blank" rel="noopener noreferrer" className="underline">
                  {link.name}
                </a>
              </th>
              <td className="py-2 pr-3">{link.network}</td>
              <td className="py-2 pr-3 text-muted">{link.disclosure_text}</td>
              <td className="py-2 pr-3">
                {link.is_active ? t('monetization.links.yes') : t('monetization.links.no')}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function MonetizationTab() {
  const { slug = '' } = useParams();
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const projectId = projects.data?.items.find((item) => item.slug === slug)?.id ?? '';

  const query = api.useQuery(
    'get',
    MONETIZATION_PATH,
    { params: { path: { project_id: projectId } } },
    { enabled: projectId !== '' },
  );
  const collect = api.useMutation('post', COLLECT_PATH);
  const [collectState, setCollectState] = useState<'idle' | 'queued' | 'failed'>('idle');

  if (query.isError) {
    return (
      <QueryError
        message={t('monetization.error')}
        onRetry={() => {
          void query.refetch();
        }}
      />
    );
  }
  if (!query.data) {
    return (
      <p role="status" className="text-sm text-muted">
        {t('monetization.loading')}
      </p>
    );
  }

  const data: MonetizationReport = query.data;

  function startCollect() {
    setCollectState('idle');
    collect.mutate(
      { params: { path: { project_id: projectId } } },
      {
        onSuccess: () => {
          setCollectState('queued');
        },
        onError: () => {
          setCollectState('failed');
        },
      },
    );
  }

  return (
    <section
      aria-labelledby="monetization-title"
      className="flex flex-col gap-4 rounded-[var(--radius-card)] border border-border bg-surface p-4"
    >
      <h2 id="monetization-title" className="text-lg font-medium text-text">
        {t('monetization.title')}
      </h2>
      <p className="text-sm text-muted">{t('monetization.intro')}</p>
      <p role="note" className="text-sm text-warning-fg">
        {t('monetization.notice')}
      </p>
      <p className="text-xs text-muted">
        {fill(t('monetization.verified'), {
          subs: INTEGER.format(data.thresholds.subscribers),
          hours: INTEGER.format(data.thresholds.watch_hours_12m),
          shorts: INTEGER.format(data.thresholds.shorts_views_90d),
          date: data.thresholds.verified_on,
        })}
      </p>

      <div>
        <button
          type="button"
          disabled={collect.isPending}
          onClick={startCollect}
          className="rounded-[var(--radius-control)] border border-border px-3 py-1 text-text hover:bg-surface-2 disabled:opacity-50"
        >
          {t('monetization.collect')}
        </button>
      </div>
      {collectState === 'queued' ? (
        <p role="status" className="text-sm text-success-fg">
          {t('monetization.collecting')}
        </p>
      ) : null}
      {collectState === 'failed' ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('monetization.collectError')}
        </p>
      ) : null}

      <StageSection data={data} />

      <div className="flex flex-col gap-2">
        <h3 className="text-sm font-medium text-text">{t('monetization.plan.title')}</h3>
        <p className="text-sm text-text">{data.plan}</p>
      </div>

      <div className="flex flex-col gap-3">
        <h3 className="text-sm font-medium text-text">{t('monetization.links.title')}</h3>
        <LinksTable links={data.links} />
        <LinkForm
          projectId={projectId}
          onSaved={() => {
            void query.refetch();
          }}
        />
      </div>
    </section>
  );
}
