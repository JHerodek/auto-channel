import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { KeyboardEvent } from 'react';
import { useParams } from 'react-router-dom';

import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { Button } from '@/components/Button';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { EmptyState } from '@/components/EmptyState';
import { QueryError } from '@/components/QueryError';
import { Skeleton } from '@/components/Skeleton';
import { useToast } from '@/components/Toaster';
import { t } from '@/lib/i18n';

const COMMENTS_PATH = '/api/v1/projects/{project_id}/comments';
const APPROVE_PATH = '/api/v1/projects/{project_id}/comments/{comment_id}/actions/approve-reply';
const REGENERATE_PATH =
  '/api/v1/projects/{project_id}/comments/{comment_id}/actions/regenerate-draft';
const IGNORE_PATH = '/api/v1/projects/{project_id}/comments/{comment_id}/actions/ignore';

type Filter = 'new' | 'drafted' | 'flagged' | 'replied';

const PLATFORMS = ['youtube', 'tiktok', 'instagram', 'x'] as const;

const FILTERS: Array<{ value: Filter; labelKey: string }> = [
  { value: 'new', labelKey: 'engagement.filter.new' },
  { value: 'drafted', labelKey: 'engagement.filter.drafted' },
  { value: 'flagged', labelKey: 'engagement.filter.flagged' },
  { value: 'replied', labelKey: 'engagement.filter.replied' },
];

/**
 * Comentários (rota /p/:slug/engagement): caixa de entrada com rascunho da IA, aprovação e envio.
 * Comentário sinalizado não tem rascunho: a resposta é escrita por humano e exige confirmação.
 * O texto dos comentários é sempre exibido como texto puro (nunca como HTML).
 */
export default function EngagementPage() {
  const { slug = '' } = useParams();
  const [filter, setFilter] = useState<Filter>('drafted');
  const [platform, setPlatform] = useState<string>('all');
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const project = projects.data?.items.find((item) => item.slug === slug);
  const projectId = project?.id ?? '';
  const comments = api.useQuery(
    'get',
    COMMENTS_PATH,
    {
      params: {
        path: { project_id: projectId },
        query: {
          status: filter,
          limit: 50,
          ...(platform === 'all' ? {} : { platform }),
        },
      },
    },
    { enabled: projectId !== '' },
  );

  if (projects.isError || comments.isError) {
    return (
      <QueryError
        message={t('engagement.loadFailed')}
        onRetry={() => {
          // Refaz as duas consultas: a lista de projetos também pode ser a que falhou.
          void projects.refetch();
          void comments.refetch();
        }}
      />
    );
  }

  return (
    <section className="space-y-6 p-4" aria-labelledby="engagement-title">
      <h1 id="engagement-title" className="text-2xl font-semibold">
        {t('engagement.title')}
      </h1>

      <div role="group" aria-label={t('engagement.filters')} className="flex flex-wrap gap-2">
        {FILTERS.map((item) => (
          <button
            key={item.value}
            type="button"
            aria-pressed={filter === item.value}
            onClick={() => {
              setFilter(item.value);
            }}
            className={
              filter === item.value
                ? 'rounded-md bg-accent px-3 py-1 text-sm text-on-accent'
                : 'rounded-md border border-border px-3 py-1 text-sm text-text'
            }
          >
            {t(item.labelKey)}
          </button>
        ))}
        <Button onClick={() => void comments.refetch()} className="ml-auto">
          {t('engagement.empty.refresh')}
        </Button>
        <label className="flex items-center gap-2 text-sm text-muted">
          {t('engagement.platform')}
          <select
            value={platform}
            onChange={(event) => {
              setPlatform(event.target.value);
            }}
            className="rounded-md border border-border bg-surface px-2 py-1 text-text"
          >
            <option value="all">{t('engagement.platform.all')}</option>
            {PLATFORMS.map((item) => (
              <option key={item} value={item}>
                {t(`distribution.platform.${item}`)}
              </option>
            ))}
          </select>
        </label>
      </div>

      {comments.data === undefined ? (
        <Skeleton rows={3} label={t('engagement.loading')} />
      ) : comments.data.length === 0 ? (
        <EmptyState
          title={t('engagement.empty.title')}
          description={t('engagement.empty.description')}
          action={
            filter === 'drafted'
              ? { label: t('engagement.empty.refresh'), onClick: () => void comments.refetch() }
              : {
                  label: t('engagement.empty.showDrafts'),
                  onClick: () => {
                    setFilter('drafted');
                  },
                }
          }
        />
      ) : (
        <ul className="flex flex-col gap-3">
          {comments.data.map((comment) => (
            <li key={comment.id}>
              <CommentCard
                // O rascunho editável recomeça do servidor quando a IA gera outro (novo id ou texto).
                key={`${comment.id}:${comment.reply?.id ?? ''}:${comment.reply?.draft_text ?? ''}`}
                projectId={projectId}
                comment={comment}
              />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

type CommentView = components['schemas']['CommentOut'];

function CommentCard({ projectId, comment }: { projectId: string; comment: CommentView }) {
  const queryClient = useQueryClient();
  const flagged = comment.risk_flags.length > 0 || comment.status === 'flagged';
  const initialText = comment.reply?.final_text ?? comment.reply?.draft_text ?? '';
  const [text, setText] = useState(flagged ? '' : initialText);
  const [confirmed, setConfirmed] = useState(false);
  const [confirmSend, setConfirmSend] = useState(false);
  const toast = useToast();

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['get', COMMENTS_PATH] });
  const approve = api.useMutation('post', APPROVE_PATH, {
    onSuccess: () => {
      toast.show(t('engagement.approved'), 'success');
      void invalidate();
    },
  });
  const regenerate = api.useMutation('post', REGENERATE_PATH, {
    onSuccess: () => {
      toast.show(t('engagement.regenerating'), 'success');
      void invalidate();
    },
  });
  const ignore = api.useMutation('post', IGNORE_PATH, {
    onSuccess: () => {
      toast.show(t('engagement.ignored'), 'success');
      void invalidate();
    },
  });

  const open = comment.status === 'drafted' || comment.status === 'new' || flagged;
  const canApprove = flagged
    ? confirmed && text.trim() !== ''
    : comment.status === 'drafted' && !approve.isPending;

  function submitApprove() {
    if (!canApprove) return;
    approve.mutate({
      params: { path: { project_id: projectId, comment_id: comment.id } },
      body: { text: text.trim() === '' ? null : text.trim(), confirm_flagged: flagged },
    });
  }

  // Atalho `A` no cartão em foco (sem disparar enquanto se digita no campo de texto). Enviar a
  // resposta é público e irreversível, então o atalho só abre a confirmação; o envio é no diálogo.
  function onKeyDown(event: KeyboardEvent<HTMLElement>) {
    if (event.target !== event.currentTarget || event.repeat) return;
    if (event.key.toLowerCase() === 'a' && !flagged && canApprove) setConfirmSend(true);
  }

  return (
    <article
      tabIndex={0}
      onKeyDown={onKeyDown}
      aria-label={t('engagement.card.label')}
      className="flex flex-col gap-3 rounded-md border border-border bg-surface p-4 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
    >
      <header className="flex flex-wrap items-center gap-2 text-sm text-muted">
        <span className="font-medium text-text">{comment.author_name}</span>
        <time dateTime={comment.published_at}>
          {new Date(comment.published_at).toLocaleString('pt-BR')}
        </time>
        {flagged ? (
          <span className="rounded-md border border-danger px-2 py-0.5 text-danger-fg">
            <span aria-hidden="true">⚑ </span>
            {t('engagement.risk.flagged')}
          </span>
        ) : null}
      </header>

      {/* Texto puro: React escapa o conteúdo; nada de dangerouslySetInnerHTML aqui. */}
      <p className="whitespace-pre-wrap text-text">{comment.text}</p>

      {flagged ? <p className="text-sm text-danger-fg">{t('engagement.risk.note')}</p> : null}

      {open ? (
        <label className="flex flex-col gap-1 text-sm text-muted">
          {flagged ? t('engagement.reply.human') : t('engagement.reply.draft')}
          <textarea
            value={text}
            maxLength={280}
            rows={3}
            onChange={(event) => {
              setText(event.target.value);
            }}
            className="rounded-md border border-border bg-bg px-3 py-2 text-text"
          />
        </label>
      ) : comment.reply ? (
        <p className="text-sm text-muted">
          {t('engagement.reply.sent')}: {comment.reply.final_text ?? comment.reply.draft_text}
        </p>
      ) : null}

      {flagged && open ? (
        <label className="flex items-center gap-2 text-sm text-text">
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(event) => {
              setConfirmed(event.target.checked);
            }}
          />
          {t('engagement.risk.confirm')}
        </label>
      ) : null}

      {open ? (
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" onClick={submitApprove} disabled={!canApprove}>
            {t('engagement.action.approve')}
          </Button>
          {!flagged && comment.status === 'drafted' ? (
            <Button
              onClick={() => {
                regenerate.mutate({
                  params: { path: { project_id: projectId, comment_id: comment.id } },
                });
              }}
              disabled={regenerate.isPending}
            >
              <span aria-hidden="true">↻ </span>
              {t('engagement.action.regenerate')}
            </Button>
          ) : null}
          <Button
            onClick={() => {
              ignore.mutate({
                params: { path: { project_id: projectId, comment_id: comment.id } },
              });
            }}
            disabled={ignore.isPending}
          >
            {t('engagement.action.ignore')}
          </Button>
        </div>
      ) : null}

      {approve.isError || ignore.isError || regenerate.isError ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('engagement.actionFailed')}
        </p>
      ) : null}

      <ConfirmDialog
        open={confirmSend}
        title={t('engagement.confirmSend.title')}
        description={
          <>
            <p>{t('engagement.confirmSend.description')}</p>
            <p className="mt-2 whitespace-pre-wrap text-text">{text}</p>
          </>
        }
        confirmLabel={t('engagement.action.approve')}
        onCancel={() => {
          setConfirmSend(false);
        }}
        onConfirm={() => {
          setConfirmSend(false);
          submitApprove();
        }}
      />
    </article>
  );
}
