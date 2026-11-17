import { useCallback, useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';

import { useHotkey } from '@/hooks/useHotkey';
import { t } from '@/lib/i18n';

import { ChapterView } from './ChapterView';
import { CHAPTERS, chapterForPath } from './useManual';

export const HELP_OPEN_EVENT = 'ac:help-open';
const HELP_KEYS = ['?', 'F1'];

/** Painel de ajuda contextual (`?` e `F1`): mostra o capítulo da tela atual, sem sair dela. */
export function HelpPanel() {
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const toggle = useCallback(() => {
    setOpen((value) => !value);
  }, []);

  useHotkey(HELP_KEYS, toggle);

  useEffect(() => {
    const show = () => {
      setOpen(true);
    };
    window.addEventListener(HELP_OPEN_EVENT, show);
    return () => {
      window.removeEventListener(HELP_OPEN_EVENT, show);
    };
  }, []);

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  if (!open) return null;
  const chapter = chapterForPath(location.pathname);

  return (
    <aside
      aria-label={t('help.panel')}
      className="fixed inset-y-0 right-0 z-40 w-full max-w-md overflow-y-auto border-l border-border bg-surface p-5 shadow-lg"
    >
      <div className="mb-4 flex items-center justify-between">
        <h2 className="text-base font-semibold">{chapter ? chapter.title : t('help.panel')}</h2>
        <button
          type="button"
          onClick={() => {
            setOpen(false);
          }}
          className="rounded-[var(--radius-control)] border border-border px-2 py-1 text-sm"
        >
          {t('help.close')}
        </button>
      </div>
      {chapter ? (
        <ChapterView chapter={chapter} />
      ) : (
        <ul className="space-y-1 text-sm">
          {CHAPTERS.map((item) => (
            <li key={item.id}>
              <a href={`/help/${item.id}`} className="text-accent underline">
                {item.title}
              </a>
            </li>
          ))}
        </ul>
      )}
    </aside>
  );
}
