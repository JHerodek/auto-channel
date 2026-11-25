import { t } from '@/lib/i18n';
import { chartAxisLine, chartTick, chartTooltip } from '../charts/chartTheme';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

export interface SeriesPoint {
  date: string; // AAAA-MM-DD
  value: number;
}

interface ViewsChartProps {
  data: SeriesPoint[];
  label: string;
  fuso?: string; // fuso do projeto para as datas do eixo
}

const NUMBER = new Intl.NumberFormat('pt-BR');

/** Série temporal (F4-T02a). Cor só por token `--chart-1`; tabela oculta para leitores de tela. */
export function ViewsChart({ data, label, fuso = 'UTC' }: ViewsChartProps) {
  const reduceMotion =
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const dayFormat = new Intl.DateTimeFormat('pt-BR', {
    day: '2-digit',
    month: '2-digit',
    timeZone: fuso,
  });
  const formatDay = (iso: string) => dayFormat.format(new Date(`${iso}T12:00:00Z`));

  return (
    <figure aria-label={label} className="h-64 w-full">
      {/* O gráfico é só visual: a leitura para leitor de tela vem da tabela sr-only abaixo. */}
      <div aria-hidden="true" className="h-full w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart
            data={data}
            accessibilityLayer={false}
            margin={{ top: 8, right: 16, bottom: 0, left: 0 }}
          >
            <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
            <XAxis
              dataKey="date"
              tickFormatter={formatDay}
              tick={chartTick}
              axisLine={chartAxisLine}
            />
            <YAxis
              tickFormatter={(v: number) => NUMBER.format(v)}
              tick={chartTick}
              axisLine={chartAxisLine}
            />
            <Tooltip
              {...chartTooltip}
              labelFormatter={(value) => (typeof value === 'string' ? formatDay(value) : '')}
              formatter={(value) => NUMBER.format(Number(value))}
            />
            <Line
              type="monotone"
              dataKey="value"
              name={label}
              stroke="var(--chart-1)"
              strokeWidth={2}
              dot={false}
              isAnimationActive={!reduceMotion}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <table className="sr-only">
        <caption>{label}</caption>
        <thead>
          <tr>
            <th scope="col">{t('analytics.views.date')}</th>
            <th scope="col">{t('analytics.views.value')}</th>
          </tr>
        </thead>
        <tbody>
          {data.map((point) => (
            <tr key={point.date}>
              <td>{formatDay(point.date)}</td>
              <td>{NUMBER.format(point.value)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}
