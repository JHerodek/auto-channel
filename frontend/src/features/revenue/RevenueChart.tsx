import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

import type { components } from '@/api/schema';
import { t } from '@/lib/i18n';

import { chartAxisLine, chartTick, chartTooltip } from '../charts/chartTheme';
import { chartColor, sourceLabel, streamLabel } from './labels';
import { formatUsd } from './money';

type SeriesDay = components['schemas']['RevenueSeriesDayOut'];

interface RevenueChartProps {
  days: SeriesDay[];
  keys: string[];
  group: 'source' | 'stream';
}

const NUMBER = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 2 });

function labelOf(group: 'source' | 'stream', key: string): string {
  return group === 'source' ? sourceLabel(key) : streamLabel(key);
}

/**
 * Receita por dia empilhada por fonte (ou por fluxo). Cor só por token `--chart-N`; a legenda é
 * texto, e a tabela oculta traz os mesmos valores para leitores de tela.
 */
export function RevenueChart({ days, keys, group }: RevenueChartProps) {
  if (days.length === 0) {
    return <p className="text-sm text-muted">{t('revenue.chart.empty')}</p>;
  }
  const data = days.map((day) => {
    const row: Record<string, string | number> = { day: day.day };
    for (const key of keys) row[key] = Number(day.values[key] ?? '0');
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
            <BarChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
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
                  formatUsd(String(value)),
                  labelOf(group, String(name)),
                ]}
              />
              {keys.map((key, index) => (
                <Bar
                  key={key}
                  dataKey={key}
                  name={key}
                  stackId="revenue"
                  fill={chartColor(index)}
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
                  <td key={key}>{formatUsd(day.values[key] ?? '0')}</td>
                ))}
                <td>{formatUsd(day.total_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </figure>
      <ul aria-label={t('revenue.chart.title')} className="flex flex-wrap gap-4 text-sm text-text">
        {keys.map((key, index) => (
          <li key={key} className="flex items-center gap-2">
            <span
              aria-hidden="true"
              className="inline-block h-3 w-3 rounded-sm"
              style={{ backgroundColor: chartColor(index) }}
            />
            <span>{labelOf(group, key)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
