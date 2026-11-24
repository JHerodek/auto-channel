import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

export const COMMENTS_PATH = '/api/v1/projects/{project_id}/comments';
const APPROVE_PATH = '/api/v1/projects/{project_id}/comments/{comment_id}/actions/approve-reply';
const IGNORE_PATH = '/api/v1/projects/{project_id}/comments/{comment_id}/actions/ignore';

export interface CommentRow {
  id: string;
  author_name: string;
  text: string;
  risk_flags: string[];
  status: string;
  reply: { draft_text: string; status: string } | null;
}

interface CommentCardProps {
  projectId: string;
  comment: CommentRow;
}

/** Um comentário: texto puro, selo de risco, rascunho editável e as ações da caixa de entrada. */
export function CommentCard({ projectId, comment }: CommentCardProps) {
  const queryClient = useQueryClient();
  const flagged = comment.status === 'flagged';
  const [text, setText] = useState(comment.reply?.draft_text ?? '');
  const [confirmed, setConfirmed] = useState(false);
  const [failed, setFailed] = useState(false);

  function refresh() {
    setFailed(false);
    void queryClient.invalidateQueries({ queryKey: ['get', COMMENTS_PATH] });
  }

  const approve = api.useMutation('post', APPROVE_PATH, {
    onSuccess: refresh,
    onError: () => {
      setFailed(true);
    },
  });
  const ignore = api.useMutation('post', IGNORE_PATH, {
    onSuccess: refresh,
    onError: () => {
      setFailed(true);
    },
  });

  const done = comment.status === 'approved' || comment.status === 'replied';
  const ignored = comment.status === 'ignored';
  // Sinalizado: só envia com texto escrito por humano e confirmação explícita.
  const canApprove = text.trim() !== '' && (!flagged || confirmed);

  return (
    <article
      aria-labelledby={`comment-${comment.id}`}
      tabIndex={0}
      onKeyDown={(event) => {
        // Atalho `A`: aprova o item em foco (só com o cartão focado, nunca dentro de um campo).
        if (event.target !== event.currentTarget) return;
        if (event.key.toLowerCase() !== 'a' || !canApprove || done || ignored) return;
        approve.mutate({
          params: { path: { project_id: projectId, comment_id: comment.id } },
          body: { text: text.trim(), confirm_flagged: flagged },
        });
      }}
      className="flex flex-col gap-3 rounded-[var(--radius-control)] border border-border bg-surface p-4"
    >
      <header className="flex flex-wrap items-center gap-2">
        <h3 id={`comment-${comment.id}`} className="font-semibold">
          {comment.author_name}
        </h3>
        <span className="rounded-md border border-border px-2 py-0.5 text-xs text-muted">
          {t(`engagement.status.${comment.status}`)}
        </span>
        {comment.risk_flags.map((flag) => (
          <span
            key={flag}
            className="rounded-md border border-danger-fg px-2 py-0.5 text-xs text-danger-fg"
          >
            <span aria-hidden="true">⚠ </span>
            {t(`engagement.risk.${flag}`)}
          </span>
        ))}
      </header>

      {/* Texto puro: React escapa tudo; nunca usar HTML bruto aqui. */}
      <p className="whitespace-pre-wrap text-text">{comment.text}</p>

      {flagged ? <p className="text-sm text-danger-fg">{t('engagement.flaggedHint')}</p> : null}

      {!done && !ignored ? (
        <form
          className="flex flex-col gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (!canApprove) return;
            approve.mutate({
              params: { path: { project_id: projectId, comment_id: comment.id } },
              body: { text: text.trim(), confirm_flagged: flagged },
            });
          }}
        >
          <label className="flex flex-col gap-1 text-sm text-muted">
            {t('engagement.reply.label')}
            <textarea
              value={text}
              maxLength={280}
              rows={3}
              onChange={(event) => {
                setText(event.target.value);
              }}
              className="rounded-md border border-border bg-surface px-3 py-2 text-text"
            />
          </label>
          {flagged ? (
            <label className="flex items-center gap-2 text-sm text-text">
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(event) => {
                  setConfirmed(event.target.checked);
                }}
              />
              {t('engagement.confirmFlagged')}
            </label>
          ) : null}
          <div className="flex flex-wrap gap-2">
            <button type="submit" disabled={!canApprove || approve.isPending}>
              {t('engagement.approve')}
            </button>
            <button
              type="button"
              disabled={ignore.isPending}
              onClick={() => {
                ignore.mutate({
                  params: { path: { project_id: projectId, comment_id: comment.id } },
                });
              }}
            >
              {t('engagement.ignore')}
            </button>
          </div>
        </form>
      ) : null}

      {failed ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('engagement.actionFailed')}
        </p>
      ) : null}
    </article>
  );
}
