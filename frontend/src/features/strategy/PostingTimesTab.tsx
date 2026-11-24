// Aba Melhores horários (F4-T05): heatmap 7x24 com texto em cada célula e sugestões de agendamento.
// TODO(F4-T14): documentar a aba e a sugestão no manual (docs/manual/, /help).
import { t } from '@/lib/i18n';

import { usePostingTimes } from './usePostingTimes';

const HOURS = Array.from({ length: 24 }, (_, hour) => hour);
const DAYS = Array.from({ length: 7 }, (_, day) => day);

function fill(template: string, values: Record<string, string | number>): string {
  return Object.entries(values).reduce(
    (text, [name, value]) => text.replace(`{${name}}`, String(value)),
    template,
  );
}

/** Texto de uma célula, também usado como tooltip e nome acessível: "terça 12h: 120 views em média". */
export function cellLabel(day: number, hour: number, meanViews: number): string {
  return fill(t('strategy.posting.cell'), {
    day: t(`strategy.posting.day.${String(day)}`),
    hour,
    views: Math.round(meanViews),
  });
}

/** Rótulo de uma sugestão no fuso do projeto, ex.: "quinta-feira, 26/11, 19:00". */
export function formatSlot(startsAt: string, timeZone: string): string {
  return new Intl.DateTimeFormat('pt-BR', {
    weekday: 'long',
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    timeZone,
  }).format(new Date(startsAt));
}

interface PostingTimesTabProps {
  projectId: string;
  timeZone: string;
}

export default function PostingTimesTab({ projectId, timeZone }: PostingTimesTabProps) {
  const query = usePostingTimes(projectId);

  if (query.isError) {
    return (
      <p role="alert" className="text-sm text-danger-fg">
        {t('strategy.posting.error')}
      </p>
    );
  }
  if (!query.data) {
    return (
      <p role="status" className="text-sm text-muted">
        {t('strategy.posting.loading')}
      </p>
    );
  }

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

      <div className="overflow-x-auto">
        <table className="border-separate border-spacing-0.5 text-xs text-text">
          <thead>
            <tr>
              <th scope="col" className="sr-only">
                {t('strategy.posting.title')}
              </th>
              {HOURS.map((hour) => (
                <th key={hour} scope="col" className="px-0.5 font-normal text-muted">
                  {hour}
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
                  const intensity = data.matrix[day]?.[hour] ?? null;
                  const meanViews = data.mean_views[day]?.[hour] ?? null;
                  if (intensity === null || meanViews === null) {
                    return (
                      <td
                        key={hour}
                        className="h-6 w-6 rounded-sm border border-dashed border-border"
                      >
                        <span className="sr-only">{t('strategy.posting.noData')}</span>
                      </td>
                    );
                  }
                  const label = cellLabel(day, hour, meanViews);
                  return (
                    <td
                      key={hour}
                      title={label}
                      className="h-6 w-6 rounded-sm"
                      style={{
                        backgroundColor: 'var(--chart-1)',
                        opacity: 0.15 + 0.85 * intensity,
                      }}
                    >
                      <span className="sr-only">{label}</span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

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
