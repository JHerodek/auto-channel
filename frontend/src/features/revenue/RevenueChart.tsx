import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

import type { components } from '@/api/schema';
import { t } from '@/lib/i18n';

import { chartAxisLine, chartTick, chartTooltip } from '../charts/chartTheme';
import { seriesColor, seriesSlot, sourceLabel, streamLabel } from './labels';
import { USD_VIEW, type MoneyView } from './money';

type SeriesDay = components['schemas']['RevenueSeriesDayOut'];

interface RevenueChartProps {
  days: SeriesDay[];
  keys: string[];
  group: 'source' | 'stream';
  /** Moeda de exibição; os valores chegam em USD. Padrão: USD. */
  money?: MoneyView;
}

const NUMBER = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 2 });

function labelOf(group: 'source' | 'stream', key: string): string {
  return group === 'source' ? sourceLabel(key) : streamLabel(key);
}

/** Padrões sobrepostos à cor (WCAG 1.4.1): a série não depende só da cor para ser distinguida. */
const OVERLAYS = [
  null,
  'repeating-linear-gradient(45deg, var(--surface) 0 2px, transparent 2px 6px)',
  'radial-gradient(var(--surface) 1.5px, transparent 1.5px) 0 0 / 6px 6px',
  'repeating-linear-gradient(90deg, var(--surface) 0 2px, transparent 2px 6px)',
  'repeating-linear-gradient(0deg, var(--surface) 0 2px, transparent 2px 6px)',
] as const;

function patternId(slot: number): string {
  return `revenue-pattern-${String(slot)}`;
}

/** Definição SVG do padrão de cada posição: cor base mais um traço em `--surface`. */
function PatternDefs({ keys }: { keys: string[] }) {
  return (
    <defs>
      {keys.map((key) => {
        const slot = seriesSlot(key, keys);
        const color = seriesColor(key, keys);
        return (
          <pattern
            key={key}
            id={patternId(slot)}
            width="6"
            height="6"
            patternUnits="userSpaceOnUse"
          >
            <rect width="6" height="6" fill={color} />
            {slot === 1 && <path d="M0 6 L6 0" stroke="var(--surface)" strokeWidth="2" />}
            {slot === 2 && <circle cx="3" cy="3" r="1.3" fill="var(--surface)" />}
            {slot === 3 && <path d="M3 0 V6" stroke="var(--surface)" strokeWidth="2" />}
            {slot === 4 && <path d="M0 3 H6" stroke="var(--surface)" strokeWidth="2" />}
          </pattern>
        );
      })}
    </defs>
  );
}

/**
 * Receita por dia empilhada por fonte (ou por fluxo). Cor só por token `--chart-N`; a legenda é
 * texto, e a tabela oculta traz os mesmos valores para leitores de tela.
 */
export function RevenueChart({ days, keys, group, money = USD_VIEW }: RevenueChartProps) {
  if (days.length === 0) {
    return <p className="text-sm text-muted">{t('revenue.chart.empty')}</p>;
  }
  const data = days.map((day) => {
    const row: Record<string, string | number> = { day: day.day };
    for (const key of keys) row[key] = Number(money.amount(day.values[key] ?? '0'));
    return row;
  });
  const formatDay = (iso: string) =>
    new Intl.DateTimeFormat('pt-BR', { day: '2-digit', month: '2-digit', timeZone: 'UTC' }).format(
      new Date(`${iso}T12:00:00Z`),
    );

  return (
    <div className="flex flex-col gap-3">
      <figure aria-label={t('revenue.chart.label')} className="m-0 h-64 w-full">
        {/* O gráfico é só visual: a leitura para leitor de tela vem da tabela sr-only abaixo. */}
        <div aria-hidden="true" className="h-full w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={data}
              accessibilityLayer={false}
              margin={{ top: 8, right: 16, bottom: 0, left: 0 }}
            >
              <PatternDefs keys={keys} />
              <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
              <XAxis
                dataKey="day"
                tickFormatter={formatDay}
                tick={chartTick}
                axisLine={chartAxisLine}
              />
              <YAxis
                tickFormatter={(value: number) => NUMBER.format(value)}
                tick={chartTick}
                axisLine={chartAxisLine}
              />
              <Tooltip
                {...chartTooltip}
                labelFormatter={(value) => (typeof value === 'string' ? formatDay(value) : '')}
                formatter={(value, name) => [
                  money.formatDisplay(String(value)),
                  labelOf(group, String(name)),
                ]}
              />
              {keys.map((key) => (
                <Bar
                  key={key}
                  dataKey={key}
                  name={key}
                  stackId="revenue"
                  fill={`url(#${patternId(seriesSlot(key, keys))})`}
                  isAnimationActive={false}
                />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>
        <table className="sr-only">
          <caption>{t('revenue.chart.tableCaption')}</caption>
          <thead>
            <tr>
              <th scope="col">{t('revenue.chart.day')}</th>
              {keys.map((key) => (
                <th scope="col" key={key}>
                  {labelOf(group, key)}
                </th>
              ))}
              <th scope="col">{t('revenue.chart.total')}</th>
            </tr>
          </thead>
          <tbody>
            {days.map((day) => (
              <tr key={day.day}>
                <td>{formatDay(day.day)}</td>
                {keys.map((key) => (
                  <td key={key}>{money.format(day.values[key] ?? '0')}</td>
                ))}
                <td>{money.format(day.total_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </figure>
      <ul aria-label={t('revenue.chart.title')} className="flex flex-wrap gap-4 text-sm text-text">
        {keys.map((key) => (
          <li key={key} className="flex items-center gap-2">
            <span
              aria-hidden="true"
              className="inline-block h-3 w-3 rounded-sm border border-border"
              style={{
                backgroundColor: seriesColor(key, keys),
                backgroundImage: OVERLAYS[seriesSlot(key, keys)] ?? undefined,
              }}
            />
            <span>{labelOf(group, key)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
