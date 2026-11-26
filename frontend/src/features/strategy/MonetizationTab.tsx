// Aba Monetização (F4-T07, rota /p/:slug/strategy/monetization): estágio frente ao YPP com aviso
// de estimativa, plano por regra e links de afiliado (aviso de divulgação obrigatório).
import { useState, type FormEvent } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useParams } from 'react-router-dom';

import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { QueryError } from '@/components/QueryError';
import { useToast } from '@/components/Toaster';
import { fill, formatIsoDate } from '@/lib/format';
import { t } from '@/lib/i18n';
import { problemMessage } from '@/lib/problem';

import { LoadingBlock } from '../charts/LoadingBlock';
import { useProjectBySlug } from '../charts/useProjectBySlug';

const MONETIZATION_PATH = '/api/v1/projects/{project_id}/monetization';
const LINKS_PATH = `${MONETIZATION_PATH}/links`;
const COLLECT_PATH = `${MONETIZATION_PATH}/actions/collect`;

type MonetizationReport = components['schemas']['MonetizationOut'];
type LinkOut = components['schemas']['LinkOut'];

const NUMBER = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 1 });
const INTEGER = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 0 });

const LINK_PATH = `${MONETIZATION_PATH}/links/{link_id}`;
const REQUIRED_HINT_ID = 'monetization-link-hint';
const SAVE_ERROR_ID = 'monetization-link-error';

/** Data conferida em pt-BR; `null`/"pendente" (ainda sem conferência) vira texto próprio. */
export function verifiedDate(raw: string | null | undefined): string {
  return raw && /^\d{4}-\d{2}-\d{2}/.test(raw)
    ? formatIsoDate(raw)
    : t('strategy.monetization.notVerified');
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
      {progress.pct_subscribers === null ? (
        <p className="text-sm text-muted">{t('monetization.progress.subscribersHidden')}</p>
      ) : (
        <ProgressRow
          label={t('monetization.progress.subscribers')}
          percent={progress.pct_subscribers}
          valueText={fill(t('monetization.progress.value'), {
            percent: NUMBER.format(progress.pct_subscribers),
            value: INTEGER.format(subsValue),
            target: INTEGER.format(thresholds.subscribers),
          })}
        />
      )}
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

const HTTPS_PREFIX = /^https:\/\//i;

function parseTags(raw: string): string[] {
  return raw
    .split(',')
    .map((tag) => tag.trim())
    .filter((tag) => tag !== '');
}

/** Formulário de link: cria (sem `link`) ou edita (com `link`, via PATCH). */
function LinkForm({
  projectId,
  link,
  onSaved,
  onCancel,
}: {
  projectId: string;
  link?: LinkOut;
  onSaved: () => void;
  onCancel?: () => void;
}) {
  const toast = useToast();
  const editing = link !== undefined;
  const [name, setName] = useState(link?.name ?? '');
  const [url, setUrl] = useState(link?.url ?? '');
  const [network, setNetwork] = useState(link?.network ?? '');
  const [tags, setTags] = useState(link ? link.tags.join(', ') : '');
  const [disclosure, setDisclosure] = useState(link?.disclosure_text ?? '');
  const [urlError, setUrlError] = useState(false);
  const [failure, setFailure] = useState<{ cause: string | null } | null>(null);
  const create = api.useMutation('post', LINKS_PATH);
  const update = api.useMutation('patch', LINK_PATH);
  const pending = create.isPending || update.isPending;
  const describedBy = [REQUIRED_HINT_ID, urlError || failure ? SAVE_ERROR_ID : null]
    .filter(Boolean)
    .join(' ');

  function saved() {
    toast.show(t('strategy.monetization.links.saved'), 'success');
    onSaved();
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFailure(null);
    if (!HTTPS_PREFIX.test(url.trim())) {
      setUrlError(true);
      return;
    }
    setUrlError(false);
    const fields = {
      name,
      url: url.trim(),
      network,
      tags: parseTags(tags),
      disclosure_text: disclosure,
    };
    const onError = (error: unknown) => {
      setFailure({ cause: problemMessage(error) });
    };
    if (link) {
      update.mutate(
        { params: { path: { project_id: projectId, link_id: link.id } }, body: fields },
        { onSuccess: saved, onError },
      );
      return;
    }
    create.mutate(
      { params: { path: { project_id: projectId } }, body: { ...fields, is_active: true } },
      {
        onSuccess: () => {
          setName('');
          setUrl('');
          setNetwork('');
          setTags('');
          setDisclosure('');
          saved();
        },
        onError,
      },
    );
  }

  const inputClass = 'rounded-[var(--radius-control)] border border-border bg-surface px-3 py-2';
  return (
    <form
      onSubmit={submit}
      className="flex flex-col gap-3"
      aria-label={editing ? t('strategy.monetization.links.editForm') : t('monetization.links.add')}
    >
      <p id={REQUIRED_HINT_ID} className="text-xs text-muted">
        {t('monetization.links.hint')}
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="flex flex-col gap-1 text-sm text-text">
          {t('monetization.links.name')}
          <input
            required
            aria-required="true"
            aria-describedby={describedBy}
            value={name}
            onChange={(event) => {
              setName(event.target.value);
            }}
            className={inputClass}
          />
        </label>
        <label className="flex flex-col gap-1 text-sm text-text">
          {t('strategy.monetization.links.urlHttps')}
          <input
            required
            aria-required="true"
            aria-invalid={urlError}
            aria-describedby={describedBy}
            type="url"
            value={url}
            onChange={(event) => {
              setUrl(event.target.value);
            }}
            className={inputClass}
          />
        </label>
        <label className="flex flex-col gap-1 text-sm text-text">
          {t('monetization.links.network')}
          <input
            value={network}
            onChange={(event) => {
              setNetwork(event.target.value);
            }}
            className={inputClass}
          />
        </label>
        <label className="flex flex-col gap-1 text-sm text-text">
          {t('strategy.monetization.links.tags')}
          <input
            value={tags}
            onChange={(event) => {
              setTags(event.target.value);
            }}
            className={inputClass}
          />
        </label>
        <label className="flex flex-col gap-1 text-sm text-text sm:col-span-2">
          {t('monetization.links.disclosure')}
          <input
            required
            aria-required="true"
            aria-describedby={describedBy}
            value={disclosure}
            onChange={(event) => {
              setDisclosure(event.target.value);
            }}
            className={inputClass}
          />
        </label>
      </div>
      <div className="flex gap-2">
        <button
          type="submit"
          disabled={pending}
          className="rounded-[var(--radius-control)] border border-border px-3 py-1 text-text hover:bg-surface-2 disabled:opacity-50"
        >
          {editing ? t('strategy.monetization.links.saveEdit') : t('monetization.links.save')}
        </button>
        {onCancel ? (
          <button
            type="button"
            onClick={onCancel}
            className="rounded-[var(--radius-control)] border border-border px-3 py-1 text-text hover:bg-surface-2"
          >
            {t('strategy.monetization.links.cancelEdit')}
          </button>
        ) : null}
      </div>
      {urlError || failure ? (
        <p id={SAVE_ERROR_ID} role="alert" className="text-sm text-danger-fg">
          {urlError
            ? t('strategy.monetization.links.urlHttpsError')
            : t('monetization.links.saveError')}
          {failure?.cause ? ` ${failure.cause}` : ''}
        </p>
      ) : null}
    </form>
  );
}

function toggleLabel(link: LinkOut): string {
  return link.is_active
    ? t('strategy.monetization.links.deactivate')
    : t('strategy.monetization.links.activate');
}

function LinksTable({
  projectId,
  links,
  onChanged,
}: {
  projectId: string;
  links: LinkOut[];
  onChanged: () => void;
}) {
  const toast = useToast();
  const update = api.useMutation('patch', LINK_PATH);
  const remove = api.useMutation('delete', LINK_PATH);
  const [toDelete, setToDelete] = useState<LinkOut | null>(null);
  const [editing, setEditing] = useState<LinkOut | null>(null);
  const [failure, setFailure] = useState<{ name: string; cause: string | null } | null>(null);
  const busy = update.isPending || remove.isPending;

  function toggle(link: LinkOut) {
    setFailure(null);
    update.mutate(
      {
        params: { path: { project_id: projectId, link_id: link.id } },
        body: { is_active: !link.is_active },
      },
      {
        onSuccess: () => {
          toast.show(
            link.is_active
              ? t('strategy.monetization.links.deactivated')
              : t('strategy.monetization.links.activated'),
            'success',
          );
          onChanged();
        },
        onError: (error) => {
          setFailure({ name: link.name, cause: problemMessage(error) });
        },
      },
    );
  }

  function confirmDelete() {
    if (toDelete === null) return;
    const link = toDelete;
    setFailure(null);
    remove.mutate(
      { params: { path: { project_id: projectId, link_id: link.id } } },
      {
        onSuccess: () => {
          setToDelete(null);
          toast.show(t('strategy.monetization.links.deleted'), 'success');
          onChanged();
        },
        onError: (error) => {
          setToDelete(null);
          setFailure({ name: link.name, cause: problemMessage(error) });
        },
      },
    );
  }

  if (links.length === 0) {
    return <p className="text-sm text-muted">{t('monetization.links.empty')}</p>;
  }
  return (
    <div className="overflow-x-auto">
      {failure ? (
        <p role="alert" className="pb-2 text-sm text-danger-fg">
          {fill(t('strategy.monetization.links.actionError'), { name: failure.name })}
          {failure.cause ? ` ${failure.cause}` : ''}
        </p>
      ) : null}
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
            <th scope="col" className="py-2 pr-3 font-medium">
              {t('strategy.monetization.links.col.actions')}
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
              <td className="flex flex-wrap gap-2 py-2 pr-3">
                <button
                  type="button"
                  disabled={busy}
                  aria-label={`${toggleLabel(link)}: ${link.name}`}
                  onClick={() => {
                    toggle(link);
                  }}
                  className="rounded-[var(--radius-control)] border border-border px-2 py-1 text-text hover:bg-surface-2 disabled:opacity-50"
                >
                  {toggleLabel(link)}
                </button>
                <button
                  type="button"
                  disabled={busy}
                  aria-label={`${t('strategy.monetization.links.edit')}: ${link.name}`}
                  onClick={() => {
                    setEditing(link);
                  }}
                  className="rounded-[var(--radius-control)] border border-border px-2 py-1 text-text hover:bg-surface-2 disabled:opacity-50"
                >
                  {t('strategy.monetization.links.edit')}
                </button>
                <button
                  type="button"
                  disabled={busy}
                  aria-label={`${t('strategy.monetization.links.delete')}: ${link.name}`}
                  onClick={() => {
                    setToDelete(link);
                  }}
                  className="rounded-[var(--radius-control)] border border-border px-2 py-1 text-danger-fg hover:bg-surface-2 disabled:opacity-50"
                >
                  {t('strategy.monetization.links.delete')}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {editing ? (
        <div className="mt-4 rounded-[var(--radius-card)] border border-border p-3">
          <h4 className="pb-2 text-sm font-medium text-text">
            {fill(t('strategy.monetization.links.editTitle'), { name: editing.name })}
          </h4>
          <LinkForm
            key={editing.id}
            projectId={projectId}
            link={editing}
            onSaved={() => {
              setEditing(null);
              onChanged();
            }}
            onCancel={() => {
              setEditing(null);
            }}
          />
        </div>
      ) : null}
      <ConfirmDialog
        open={toDelete !== null}
        title={t('strategy.monetization.links.deleteTitle')}
        description={
          toDelete
            ? fill(t('strategy.monetization.links.deleteDescription'), { name: toDelete.name })
            : ''
        }
        confirmLabel={t('strategy.monetization.links.delete')}
        danger
        confirmDisabled={remove.isPending}
        onConfirm={confirmDelete}
        onCancel={() => {
          setToDelete(null);
        }}
      />
    </div>
  );
}

export default function MonetizationTab() {
  const { slug = '' } = useParams();
  const queryClient = useQueryClient();
  const toast = useToast();
  const { projects, projectId, notFound } = useProjectBySlug(slug);

  const query = api.useQuery(
    'get',
    MONETIZATION_PATH,
    { params: { path: { project_id: projectId } } },
    { enabled: projectId !== '' },
  );
  const collect = api.useMutation('post', COLLECT_PATH);
  const [collectFailure, setCollectFailure] = useState<{ cause: string | null } | null>(null);

  if (projects.isError) {
    return (
      <QueryError
        message={t('monetization.error')}
        onRetry={() => {
          void projects.refetch();
        }}
      />
    );
  }
  if (notFound) {
    return (
      <p role="status" className="text-sm text-muted">
        {t('strategy.posting.projectNotFound')}
      </p>
    );
  }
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
  if (!query.data) return <LoadingBlock className="h-40" label={t('monetization.loading')} />;

  const data: MonetizationReport = query.data;

  function refreshReport() {
    void queryClient.invalidateQueries({ queryKey: ['get', MONETIZATION_PATH] });
  }

  function startCollect() {
    setCollectFailure(null);
    collect.mutate(
      { params: { path: { project_id: projectId } } },
      {
        onSuccess: () => {
          refreshReport();
          toast.show(t('monetization.collecting'), 'success');
        },
        onError: (error) => {
          setCollectFailure({ cause: problemMessage(error) });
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
          date: verifiedDate(data.thresholds.verified_on),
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
      {collectFailure ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('monetization.collectError')}
          {collectFailure.cause ? ` ${collectFailure.cause}` : ''}
        </p>
      ) : null}

      <StageSection data={data} />

      <div className="flex flex-col gap-2">
        <h3 className="text-sm font-medium text-text">{t('monetization.plan.title')}</h3>
        <p className="text-sm text-text">{data.plan}</p>
      </div>

      <div className="flex flex-col gap-3">
        <h3 className="text-sm font-medium text-text">{t('monetization.links.title')}</h3>
        <LinksTable projectId={projectId} links={data.links} onChanged={refreshReport} />
        <LinkForm projectId={projectId} onSaved={refreshReport} />
      </div>
    </section>
  );
}
