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

import type { components } from '@/api/schema';
import { t } from '@/lib/i18n';

import { chartAxisLine, chartTick, chartTooltip } from '../charts/chartTheme';

export type RetentionMarker = components['schemas']['RetentionMarkerOut'];
export type RetentionDrop = components['schemas']['RetentionDropOut'];

interface RetentionChartProps {
  curve: number[];
  markers: RetentionMarker[];
  drops: RetentionDrop[];
}

const PERCENT = new Intl.NumberFormat('pt-BR', { style: 'percent', maximumFractionDigits: 0 });

/**
 * Curva de retenção com marcas por cena (F4-T02b). A maior queda ganha destaque em `--chart-3` (contraste
 * de texto), linha mais grossa e o rótulo "maior queda"; também vem escrita na lista de cenas. Clicar numa cena mostra a narração dela.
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
            <AreaChart
              data={data}
              accessibilityLayer={false}
              margin={{ top: 16, right: 16, bottom: 0, left: 0 }}
            >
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
                  stroke={worst?.scene_id === marker.scene_id ? 'var(--chart-3)' : 'var(--muted)'}
                  strokeWidth={worst?.scene_id === marker.scene_id ? 3 : 1}
                  strokeDasharray={worst?.scene_id === marker.scene_id ? undefined : '4 4'}
                  label={{
                    value:
                      `${t('analytics.retention.scene')} ${String(marker.index)}` +
                      (worst?.scene_id === marker.scene_id
                        ? ` · ${t('analytics.retention.worstLabel')}`
                        : ''),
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
                className={
                  selected === drop.index
                    ? 'rounded-[var(--radius-control)] border border-accent bg-accent px-3 py-1 text-left text-sm text-on-accent'
                    : isWorst
                      ? 'rounded-[var(--radius-control)] border-2 border-[var(--chart-3)] px-3 py-1 text-left text-sm font-medium text-text'
                      : 'rounded-[var(--radius-control)] border border-border px-3 py-1 text-left text-sm text-text'
                }
              >
                {t('analytics.retention.scene')} {drop.index}: {t('analytics.retention.dropOf')}{' '}
                {PERCENT.format(drop.drop)}
                {isWorst ? ` ${t('analytics.retention.worst')}` : ''}
              </button>
            </li>
          );
        })}
      </ul>

      <div aria-live="polite">
        {chosen ? (
          <p className="rounded-[var(--radius-card)] border border-border bg-surface p-3 text-sm text-text">
            <span className="font-semibold">
              {t('analytics.retention.scene')} {chosen.index}:
            </span>{' '}
            {chosen.narration || t('analytics.retention.noNarration')}
          </p>
        ) : null}
      </div>

      <table className="sr-only">
        <caption>{t('analytics.retention.tableCaption')}</caption>
        <thead>
          <tr>
            <th scope="col">{t('analytics.retention.scene')}</th>
            <th scope="col">{t('analytics.retention.start')}</th>
            <th scope="col">{t('analytics.retention.end')}</th>
            <th scope="col">{t('analytics.retention.drop')}</th>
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
              <td>{PERCENT.format(drop.drop)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
