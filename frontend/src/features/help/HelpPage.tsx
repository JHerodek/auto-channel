import { useState } from 'react';
import { TOUR_START_EVENT } from '@/features/help/tour/tour';
import { Link, useParams } from 'react-router-dom';

import { t } from '@/lib/i18n';

import { ChapterView } from './ChapterView';
import { CHAPTERS, searchChapters } from './useManual';

/** `/help` e `/help/:capitulo`: sumário, busca offline e o capítulo escolhido. */
export default function HelpPage() {
  const { capitulo } = useParams();
  const [query, setQuery] = useState('');
  const hits = searchChapters(query);
  const chapter = CHAPTERS.find((item) => item.id === capitulo) ?? CHAPTERS[0];

  return (
    <div className="grid gap-6 md:grid-cols-[14rem_1fr]">
      <aside className="space-y-4">
        <button
          type="button"
          onClick={() => {
            window.dispatchEvent(new Event(TOUR_START_EVENT));
          }}
          className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text"
        >
          {t('tour.again')}
        </button>
        <label className="block text-sm">
          <span className="sr-only">{t('help.search')}</span>
          <input
            type="search"
            value={query}
            placeholder={t('help.search')}
            onChange={(event) => {
              setQuery(event.target.value);
            }}
            className="w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1 text-sm"
          />
        </label>
        {query.trim() ? (
          <ul aria-label={t('help.results')} className="space-y-1 text-sm">
            {hits.length === 0 && <li className="text-muted">{t('help.noResults')}</li>}
            {hits.map((hit) => (
              <li key={hit.id}>
                <Link to={`/help/${hit.id}`} className="text-accent-fg underline">
                  {hit.title}
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <nav aria-label={t('help.summary')}>
            <ol className="space-y-1 text-sm">
              {CHAPTERS.map((item) => (
                <li key={item.id}>
                  <Link
                    to={`/help/${item.id}`}
                    aria-current={item.id === chapter?.id ? 'page' : undefined}
                    className={
                      item.id === chapter?.id
                        ? 'font-semibold text-accent-fg'
                        : 'text-muted hover:text-text'
                    }
                  >
                    {item.title}
                  </Link>
                </li>
              ))}
            </ol>
          </nav>
        )}
      </aside>
      <section aria-labelledby="help-title">
        {chapter ? (
          <>
            <h1 id="help-title" className="mb-3 text-xl font-semibold">
              {chapter.title}
            </h1>
            <ChapterView chapter={chapter} />
          </>
        ) : (
          <p className="text-sm text-muted">{t('help.empty')}</p>
        )}
      </section>
    </div>
  );
}
