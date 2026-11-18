// Cartão "Primeiro vídeo" (F1-T32): seis itens derivados do banco, com ícone e texto.
import { useState } from 'react';
import { Link } from 'react-router-dom';

import { api } from '@/api/client';
import { useEventStream } from '@/hooks/useEventStream';
import type { InvalidationRule } from '@/hooks/useEventStream';
import { t } from '@/lib/i18n';

const CHECKLIST_PATH = '/api/v1/onboarding/checklist';
const HIDDEN_KEY = 'ac-checklist-hidden';

/** Produção e ideias mudam o checklist: a lista é atualizada pelo SSE, sem recarregar. */
const CHECKLIST_RULES: readonly InvalidationRule[] = [
  { event: 'production.updated', queryKey: ['get', CHECKLIST_PATH] },
  { event: 'idea.updated', queryKey: ['get', CHECKLIST_PATH] },
];

type ItemKey =
  | 'gemini_key'
  | 'project_created'
  | 'idea_approved'
  | 'script_approved'
  | 'video_ready'
  | 'exported_or_scheduled';

/** Tela certa para cada item pendente. Com canal aberto, leva ao canal; senão, aos canais. */
function hrefFor(key: ItemKey, slug: string | undefined): string {
  if (key === 'gemini_key') return '/settings/providers';
  if (key === 'project_created') return '/projects/new';
  if (!slug) return '/projects';
  if (key === 'idea_approved') return `/p/${slug}/ideas`;
  return `/p/${slug}/pipeline`;
}

/** Preferência de ocultar o cartão: só neste navegador (é uma comodidade, não um dado). */
function readHidden(): boolean {
  try {
    return window.localStorage.getItem(HIDDEN_KEY) === '1';
  } catch {
    return false; // sem armazenamento (janela privada): o cartão aparece
  }
}

function writeHidden(hidden: boolean): void {
  try {
    window.localStorage.setItem(HIDDEN_KEY, hidden ? '1' : '0');
  } catch {
    // sem armazenamento: a preferência vale só nesta tela
  }
}

interface FirstVideoChecklistProps {
  /** Canal de referência para os links (o primeiro da lista). */
  slug?: string | undefined;
}

export function FirstVideoChecklist({ slug }: FirstVideoChecklistProps) {
  useEventStream(undefined, CHECKLIST_RULES);
  const checklist = api.useQuery('get', CHECKLIST_PATH, {}, { retry: false });
  const [hidden, setHidden] = useState(readHidden);

  const data = checklist.data;
  if (!data) return null;
  const complete = data.done_count === data.total;
  if (complete && hidden) {
    return (
      <button
        type="button"
        onClick={() => {
          writeHidden(false);
          setHidden(false);
        }}
        className="text-sm text-accent-fg underline"
      >
        {t('overview.checklist.show')}
      </button>
    );
  }

  return (
    <section
      aria-labelledby="checklist-title"
      className="flex max-w-2xl flex-col gap-3 rounded-[var(--radius-card)] border border-border bg-surface p-4"
    >
      <div className="flex items-center justify-between gap-3">
        <h2 id="checklist-title" className="text-lg font-medium text-text">
          {t('overview.checklist.title')} · {String(data.done_count)}/{String(data.total)}
        </h2>
        {complete ? (
          <button
            type="button"
            onClick={() => {
              writeHidden(true);
              setHidden(true);
            }}
            className="text-sm text-muted underline"
          >
            {t('overview.checklist.hide')}
          </button>
        ) : null}
      </div>
      {complete ? <p className="text-sm text-text">{t('overview.checklist.done')}</p> : null}
      <ol className="flex flex-col gap-2">
        {data.items.map((item) => {
          const key = item.key;
          const isNext = data.next_key === key;
          return (
            <li key={key} className="flex flex-wrap items-center gap-2 text-sm">
              <span aria-hidden="true" className={item.done ? 'text-success-fg' : 'text-muted'}>
                {item.done ? '✓' : '○'}
              </span>
              <span className={item.done ? 'text-muted line-through' : 'text-text'}>
                {t(`overview.checklist.item.${key}`)}
              </span>
              <span className="sr-only">
                {item.done ? t('overview.checklist.doneLabel') : t('overview.checklist.todoLabel')}
              </span>
              {isNext ? (
                <Link
                  to={hrefFor(key, slug)}
                  className="ml-auto rounded-[var(--radius-control)] border border-border px-2 py-1 text-accent-fg"
                >
                  {t('overview.checklist.next')}
                </Link>
              ) : null}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
