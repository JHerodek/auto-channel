import { useState } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

import { t } from '@/lib/i18n';

import { chartAxisLine, chartTick, chartTooltip } from '../charts/chartTheme';

export interface RetentionMarker {
  scene_id: string;
  index: number;
  start_ratio: number;
  narration: string;
}

export interface RetentionDrop {
  scene_id: string;
  index: number;
  start_ratio: number;
  end_ratio: number;
  retention_at_start: number;
  retention_at_end: number;
  drop: number;
}

interface RetentionChartProps {
  curve: number[];
  markers: RetentionMarker[];
  drops: RetentionDrop[];
}

const PERCENT = new Intl.NumberFormat('pt-BR', { style: 'percent', maximumFractionDigits: 0 });

/**
 * Curva de retenção com marcas por cena (F4-T02b). A maior queda ganha destaque em `--warning`
 * e também vem escrita na lista de cenas. Clicar numa cena mostra a narração dela.
 */
export function RetentionChart({ curve, markers, drops }: RetentionChartProps) {
  const [selected, setSelected] = useState<number | null>(null);
  const data = curve.map((value, i) => ({ x: (i + 1) / curve.length, retention: value }));
  const worst = drops.reduce<RetentionDrop | null>(
    (best, drop) => (best === null || drop.drop > best.drop ? drop : best),
    null,
  );
  const chosen = markers.find((marker) => marker.index === selected) ?? null;

  return (
    <div className="flex flex-col gap-4">
      <figure aria-label={t('analytics.retention.figure')} className="h-64 w-full">
        {/* O gráfico é só visual: a leitura para leitor de tela vem da tabela sr-only abaixo. */}
        <div aria-hidden="true" className="h-full w-full">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data} margin={{ top: 16, right: 16, bottom: 0, left: 0 }}>
              <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
              <XAxis
                dataKey="x"
                type="number"
                domain={[0, 1]}
                tickFormatter={(v: number) => PERCENT.format(v)}
                tick={chartTick}
                axisLine={chartAxisLine}
              />
              <YAxis
                domain={[0, 1]}
                tickFormatter={(v: number) => PERCENT.format(v)}
                tick={chartTick}
                axisLine={chartAxisLine}
              />
              <Tooltip {...chartTooltip} formatter={(value) => PERCENT.format(Number(value))} />
              <Area
                type="monotone"
                dataKey="retention"
                name={t('analytics.retention.series')}
                stroke="var(--chart-2)"
                fill="var(--chart-2)"
                fillOpacity={0.2}
                isAnimationActive={false}
              />
              {markers.map((marker) => (
                <ReferenceLine
                  key={marker.scene_id}
                  x={marker.start_ratio}
                  stroke={worst?.scene_id === marker.scene_id ? 'var(--warning)' : 'var(--muted)'}
                  strokeDasharray="4 4"
                  label={{
                    value: `${t('analytics.retention.scene')} ${String(marker.index)}`,
                    position: 'top',
                    fill: 'var(--text)',
                  }}
                />
              ))}
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </figure>

      <ul className="flex flex-wrap gap-2" aria-label={t('analytics.retention.sceneList')}>
        {drops.map((drop) => {
          const isWorst = worst?.scene_id === drop.scene_id;
          return (
            <li key={drop.scene_id}>
              <button
                type="button"
                aria-pressed={selected === drop.index}
                onClick={() => {
                  setSelected(drop.index);
                }}
                className="rounded-[var(--radius-control)] border border-border px-3 py-1 text-left text-sm text-text"
              >
                {t('analytics.retention.scene')} {drop.index}: {t('analytics.retention.dropOf')}{' '}
                {PERCENT.format(drop.drop)}
                {isWorst ? ` ${t('analytics.retention.worst')}` : ''}
              </button>
            </li>
          );
        })}
      </ul>

      {chosen ? (
        <p className="rounded-[var(--radius-card)] border border-border bg-surface p-3 text-sm text-text">
          <span className="font-semibold">
            {t('analytics.retention.scene')} {chosen.index}:
          </span>{' '}
          {chosen.narration || t('analytics.retention.noNarration')}
        </p>
      ) : null}

      <table className="sr-only">
        <caption>{t('analytics.retention.tableCaption')}</caption>
        <thead>
          <tr>
            <th scope="col">{t('analytics.retention.scene')}</th>
            <th scope="col">{t('analytics.retention.start')}</th>
            <th scope="col">{t('analytics.retention.end')}</th>
          </tr>
        </thead>
        <tbody>
          {drops.map((drop) => (
            <tr key={drop.scene_id}>
              <td>
                {t('analytics.retention.scene')} {drop.index}
              </td>
              <td>{PERCENT.format(drop.retention_at_start)}</td>
              <td>{PERCENT.format(drop.retention_at_end)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
