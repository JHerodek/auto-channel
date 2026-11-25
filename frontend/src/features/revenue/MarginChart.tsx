import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

import type { components } from '@/api/schema';
import { t } from '@/lib/i18n';

import { chartAxisLine, chartTick, chartTooltip } from '../charts/chartTheme';
import { USD_VIEW, type MoneyView } from './money';

type MonthRow = components['schemas']['RevenueMonthOut'];

interface MarginChartProps {
  months: MonthRow[];
  /** Moeda de exibição; os valores chegam em USD. Padrão: USD. */
  money?: MoneyView;
}

const NUMBER = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 2 });

/** Mês AAAA-MM para o rótulo do eixo, ex.: "11/2026". */
function monthLabel(month: string): string {
  const [year = '', mm = ''] = month.split('-');
  return `${mm}/${year}`;
}

/**
 * Receita e custo por mês, com a margem em texto: valor com sinal (`+`/`−`) e a palavra
 * lucro ou prejuízo, nunca só a cor.
 */
export function MarginChart({ months, money = USD_VIEW }: MarginChartProps) {
  if (months.length === 0) {
    return <p className="text-sm text-muted">{t('revenue.margin.empty')}</p>;
  }
  const data = months.map((row) => ({
    month: row.month,
    revenue: Number(money.amount(row.revenue_usd)),
    cost: Number(money.amount(row.cost_usd)),
  }));

  return (
    <div className="flex flex-col gap-4">
      <figure aria-label={t('revenue.margin.label')} className="m-0 h-56 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
            <XAxis
              dataKey="month"
              tickFormatter={monthLabel}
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
              labelFormatter={(value) => (typeof value === 'string' ? monthLabel(value) : '')}
              formatter={(value, name) => [
                money.formatDisplay(String(value)),
                name === 'revenue' ? t('revenue.margin.revenue') : t('revenue.margin.cost'),
              ]}
            />
            <Line
              type="monotone"
              dataKey="revenue"
              name="revenue"
              stroke="var(--chart-1)"
              strokeWidth={2}
              dot={{ r: 4, fill: 'var(--chart-1)' }}
              isAnimationActive={false}
            />
            <Line
              type="monotone"
              dataKey="cost"
              name="cost"
              stroke="var(--chart-2)"
              strokeWidth={2}
              strokeDasharray="5 4"
              dot={{ r: 4, fill: 'var(--chart-2)' }}
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </figure>
      <table className="w-full border-collapse text-left text-sm">
        <caption className="sr-only">{t('revenue.margin.label')}</caption>
        <thead>
          <tr className="border-b border-border">
            <th scope="col" className="py-2 font-medium text-muted">
              {t('revenue.margin.month')}
            </th>
            <th scope="col" className="py-2 font-medium text-muted">
              {t('revenue.margin.revenue')}
            </th>
            <th scope="col" className="py-2 font-medium text-muted">
              {t('revenue.margin.cost')}
            </th>
            <th scope="col" className="py-2 font-medium text-muted">
              {t('revenue.margin.margin')}
            </th>
          </tr>
        </thead>
        <tbody>
          {months.map((row) => {
            const margin = Number(row.margin_usd);
            const negative = margin < 0;
            const breakeven = margin === 0;
            return (
              <tr key={row.month} className="border-b border-border">
                <td className="py-2 text-text">{monthLabel(row.month)}</td>
                <td className="py-2 text-text">{money.format(row.revenue_usd)}</td>
                <td className="py-2 text-text">{money.format(row.cost_usd)}</td>
                <td
                  className={`py-2 font-medium ${negative ? 'text-danger-fg' : breakeven ? 'text-text' : 'text-success-fg'}`}
                >
                  {money.formatSigned(row.margin_usd)}{' '}
                  <span className="font-normal text-muted">
                    (
                    {negative
                      ? t('revenue.margin.loss')
                      : breakeven
                        ? t('revenue.margin.breakeven')
                        : t('revenue.margin.profit')}
                    )
                  </span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
