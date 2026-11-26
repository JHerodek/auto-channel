import { useNavigate } from 'react-router-dom';
import type { KeyboardEvent } from 'react';

import { JobProgress } from '../queue/JobProgress';
import { t } from '@/lib/i18n';

export type CardAction = 'approve-idea' | 'retry' | 'archive';

export interface ProductionRow {
  id: string;
  working_title: string;
  status: string;
  failed_step: string | null;
  updated_at: string;
}

export interface RunningJob {
  progress: number | null;
  progress_message: string | null;
}

/** Estados em que o arquivamento é permitido (ver domain/production.py). */
const ARCHIVABLE = new Set([
  'IDEA',
  'IDEA_APPROVED',
  'SCRIPT_REVIEW',
  'REVIEW',
  'FAILED',
  'EXPORTED',
  'PUBLISHED',
]);

/** Quanto tempo se passou desde a última mudança, em pt-BR ("há 5 min"). */
export function timeAgo(iso: string, now: number = Date.now()): string {
  const minutes = Math.round((new Date(iso).getTime() - now) / 60_000);
  const formatter = new Intl.RelativeTimeFormat('pt-BR', { numeric: 'auto' });
  if (Math.abs(minutes) < 60) return formatter.format(minutes, 'minute');
  return formatter.format(Math.round(minutes / 60), 'hour');
}

interface Props {
  production: ProductionRow;
  slug: string;
  job: RunningJob | null;
  busy: boolean;
  onAction: (action: CardAction, production: ProductionRow) => void;
}

/** Cartão de uma produção na esteira: sem arrastar (o arrastar é a F3-T05). */
export function ProductionCard({ production, slug, job, busy, onAction }: Props) {
  const navigate = useNavigate();
  const open = () => void navigate(`/p/${slug}/production/${production.id}`);

  function onKey(event: KeyboardEvent<HTMLElement>) {
    // Enter nos botões do cartão aciona o botão; só o cartão em si abre o Estúdio.
    if (event.key === 'Enter' && event.target === event.currentTarget) {
      event.preventDefault();
      open();
    }
  }

  return (
    <article
      data-card
      data-production-id={production.id}
      tabIndex={0}
      onKeyDown={onKey}
      aria-label={production.working_title}
      className="space-y-2 rounded-[var(--radius-control)] border border-border bg-surface p-3 focus-visible:outline focus-visible:outline-2"
    >
      <h3 className="font-medium">{production.working_title}</h3>
      <p className="text-sm text-muted">
        {t(`pipeline.status.${production.status}`)} · {timeAgo(production.updated_at)}
      </p>
      {job ? <JobProgress value={job.progress} message={job.progress_message} /> : null}
      {production.status === 'FAILED' && production.failed_step ? (
        <p className="text-sm text-danger-fg">
          {t('pipeline.card.failedAt')}: {production.failed_step}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2 text-sm">
        {production.status === 'IDEA' ? (
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              onAction('approve-idea', production);
            }}
          >
            {t('pipeline.action.approveIdea')}
          </button>
        ) : null}
        {production.status === 'FAILED' ? (
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              onAction('retry', production);
            }}
          >
            {t('pipeline.action.retry')}
          </button>
        ) : null}
        <button type="button" onClick={open}>
          {t('pipeline.action.openStudio')}
        </button>
        {ARCHIVABLE.has(production.status) ? (
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              onAction('archive', production);
            }}
          >
            {t('pipeline.action.archive')}
          </button>
        ) : null}
      </div>
    </article>
  );
}
