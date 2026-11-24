import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

import { useReducedMotion } from '@/hooks/useReducedMotion';
import { t } from '@/lib/i18n';

export interface SeriesPoint {
  date: string; // YYYY-MM-DD (dia do calendário)
  value: number;
}

const DAY = new Intl.DateTimeFormat('pt-BR', { day: '2-digit', month: '2-digit', timeZone: 'UTC' });
const NUMBER = new Intl.NumberFormat('pt-BR');

/** Série diária de visualizações. Datas são do calendário, então o eixo usa UTC. */
export function ViewsChart({ points }: { points: SeriesPoint[] }) {
  const reduceMotion = useReducedMotion();
  const rows = points.map((point) => ({
    ...point,
    label: DAY.format(new Date(`${point.date}T00:00:00Z`)),
  }));

  return (
    <section
      aria-label={t('analytics.chart.label')}
      className="rounded-[var(--radius-card)] border border-border bg-surface p-[1.4rem]"
    >
      <h2 className="mb-2 text-lg font-semibold text-text">{t('analytics.chart.label')}</h2>
      {/* O gráfico é visual; a mesma informação está na tabela oculta abaixo, para leitor de tela. */}
      <div aria-hidden="true" className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="var(--border)" vertical={false} />
            <XAxis dataKey="label" stroke="var(--muted)" tickLine={false} minTickGap={16} />
            <YAxis stroke="var(--muted)" tickLine={false} width={48} allowDecimals={false} />
            <Tooltip
              formatter={(value) => NUMBER.format(Number(value))}
              contentStyle={{
                background: 'var(--surface)',
                border: '1px solid var(--border)',
                color: 'var(--text)',
              }}
            />
            <Line
              type="monotone"
              dataKey="value"
              name={t('analytics.stat.views')}
              stroke="var(--chart-1)"
              strokeWidth={2}
              dot={false}
              isAnimationActive={!reduceMotion}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <table className="sr-only">
        <caption>{t('analytics.chart.tableCaption')}</caption>
        <thead>
          <tr>
            <th scope="col">{t('analytics.table.published')}</th>
            <th scope="col">{t('analytics.stat.views')}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.date}>
              <td>{row.label}</td>
              <td>{NUMBER.format(row.value)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
