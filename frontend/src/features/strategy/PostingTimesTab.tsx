// Aba Melhores horários (F4-T05): heatmap 7x24 com texto em cada célula e sugestões de agendamento.
import { useRef, useState } from 'react';

import { QueryError } from '@/components/QueryError';
import { fill, formatSlot } from '@/lib/format';
import { t } from '@/lib/i18n';

import { LoadingBlock } from '../charts/LoadingBlock';

import { usePostingTimes } from './usePostingTimes';

const HOURS = Array.from({ length: 24 }, (_, hour) => hour);
const DAYS = Array.from({ length: 7 }, (_, day) => day);

/** Texto de uma célula, também usado como tooltip e nome acessível: "terça 12h: 120 views em média". */
export function cellLabel(day: number, hour: number, meanViews: number): string {
  return fill(t('strategy.posting.cell'), {
    day: t(`strategy.posting.day.${String(day)}`),
    hour,
    views: Math.round(meanViews),
  });
}

const VIEWS = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 0 });
const cellColor = (intensity: number) =>
  `color-mix(in srgb, var(--chart-1) ${String(Math.round((0.15 + 0.85 * intensity) * 100))}%, transparent)`;

interface HeatmapProps {
  matrix: (number | null)[][];
  meanViews: (number | null)[][];
}

/** Heatmap 7x24. Uma célula por vez é tabulável (setas movem); o valor focado aparece em texto. */
function Heatmap({ matrix, meanViews }: HeatmapProps) {
  const [active, setActive] = useState(() => {
    for (const [day, row] of meanViews.entries()) {
      const hour = row.findIndex((value) => value !== null);
      if (hour >= 0) return { day, hour };
    }
    return { day: 0, hour: 0 };
  });
  const [readout, setReadout] = useState<string | null>(null);
  const tableRef = useRef<HTMLTableElement>(null);
  const values = meanViews.flat().filter((value): value is number => value !== null);
  const min = values.length > 0 ? Math.min(...values) : 0;
  const max = values.length > 0 ? Math.max(...values) : 0;

  function focusCell(day: number, hour: number) {
    // Células sem dado não são focáveis: a seta fica onde está.
    tableRef.current
      ?.querySelector<HTMLElement>(`[data-cell="${String(day)}-${String(hour)}"]`)
      ?.focus();
  }

  function onKeyDown(event: React.KeyboardEvent, day: number, hour: number) {
    const moves: Record<string, [number, number]> = {
      ArrowUp: [-1, 0],
      ArrowDown: [1, 0],
      ArrowLeft: [0, -1],
      ArrowRight: [0, 1],
    };
    const move = moves[event.key];
    if (!move) return;
    event.preventDefault();
    focusCell(Math.min(6, Math.max(0, day + move[0])), Math.min(23, Math.max(0, hour + move[1])));
  }

  return (
    <div className="flex flex-col gap-2">
      <div className="overflow-x-auto">
        <table ref={tableRef} className="border-separate border-spacing-0.5 text-xs text-text">
          <thead>
            <tr>
              <th scope="col" className="sr-only">
                {t('strategy.posting.title')}
              </th>
              {HOURS.map((hour) => (
                <th key={hour} scope="col" className="px-0.5 font-normal text-muted">
                  {String(hour)}h
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {DAYS.map((day) => (
              <tr key={day}>
                <th scope="row" className="pr-2 text-left font-normal text-muted">
                  {t(`strategy.posting.dayShort.${String(day)}`)}
                </th>
                {HOURS.map((hour) => {
                  const intensity = matrix[day]?.[hour] ?? null;
                  const mean = meanViews[day]?.[hour] ?? null;
                  if (intensity === null || mean === null) {
                    return (
                      <td
                        key={hour}
                        className="h-6 w-6 rounded-sm border border-dashed border-border"
                      >
                        <span className="sr-only">{t('strategy.posting.noData')}</span>
                      </td>
                    );
                  }
                  const label = cellLabel(day, hour, mean);
                  return (
                    <td key={hour} className="h-6 w-6 p-0">
                      <button
                        type="button"
                        data-cell={`${String(day)}-${String(hour)}`}
                        aria-label={label}
                        title={label}
                        tabIndex={active.day === day && active.hour === hour ? 0 : -1}
                        onFocus={() => {
                          setActive({ day, hour });
                          setReadout(label);
                        }}
                        onMouseEnter={() => {
                          setReadout(label);
                        }}
                        onKeyDown={(event) => {
                          onKeyDown(event, day, hour);
                        }}
                        className="block h-6 w-6 rounded-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1"
                        style={{ backgroundColor: cellColor(intensity) }}
                      />
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p aria-live="polite" className="min-h-5 text-sm text-text">
        {readout ?? t('strategy.posting.readoutHint')}
      </p>
      <div className="flex items-center gap-2 text-xs text-muted">
        <span>
          {t('strategy.posting.legend.less')} ({VIEWS.format(min)})
        </span>
        <span
          aria-hidden="true"
          className="h-3 w-32 rounded-sm"
          style={{ background: `linear-gradient(to right, ${cellColor(0)}, ${cellColor(1)})` }}
        />
        <span>
          {t('strategy.posting.legend.more')} ({VIEWS.format(max)})
        </span>
      </div>
    </div>
  );
}

interface PostingTimesTabProps {
  projectId: string;
  timeZone: string;
}

export default function PostingTimesTab({ projectId, timeZone }: PostingTimesTabProps) {
  const query = usePostingTimes(projectId);

  if (query.isError) {
    return (
      <QueryError
        message={t('strategy.posting.error')}
        onRetry={() => {
          void query.refetch();
        }}
      />
    );
  }
  if (!query.data) return <LoadingBlock className="h-40" label={t('strategy.posting.loading')} />;

  const data = query.data;
  const sourceText =
    data.source === 'own_data'
      ? fill(t('strategy.posting.basedOn'), { count: data.sample_size })
      : t('strategy.posting.nicheDefault');

  return (
    <section
      aria-labelledby="posting-title"
      className="flex flex-col gap-4 rounded-[var(--radius-card)] border border-border bg-surface p-4"
    >
      <h2 id="posting-title" className="text-lg font-medium text-text">
        {t('strategy.posting.title')}
      </h2>
      <p className="text-sm text-muted">{t('strategy.posting.intro')}</p>
      {data.sample_size === 0 ? (
        <p className="text-sm text-muted">{t('strategy.posting.empty')}</p>
      ) : null}

      <Heatmap matrix={data.matrix} meanViews={data.mean_views} />

      <div className="flex flex-col gap-2">
        <h3 className="text-sm font-medium text-text">{t('strategy.posting.suggestions')}</h3>
        <p className="text-sm text-muted">{sourceText}</p>
        <ul className="flex flex-col gap-1 text-sm text-text">
          {data.suggestions.map((slot) => (
            <li key={slot.starts_at}>{formatSlot(slot.starts_at, timeZone)}</li>
          ))}
        </ul>
      </div>
    </section>
  );
}
