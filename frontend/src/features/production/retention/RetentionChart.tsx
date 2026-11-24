import { useState } from 'react';
import {
  Area,
  AreaChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

import { useReducedMotion } from '@/hooks/useReducedMotion';
import { t } from '@/lib/i18n';

export interface RetentionMarker {
  scene_id: string;
  index: number;
  start_s: number;
  start_ratio: number;
  narration_text: string;
}

export interface RetentionDrop {
  scene_id: string;
  index: number;
  start_ratio: number;
  retention_at_start: number;
  retention_at_end: number;
  drop: number;
}

export interface RetentionChartProps {
  curve: number[][];
  markers: RetentionMarker[];
  drops: RetentionDrop[];
}

const PERCENT = new Intl.NumberFormat('pt-BR', {
  minimumFractionDigits: 0,
  maximumFractionDigits: 0,
});
const POINTS = new Intl.NumberFormat('pt-BR', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});

/** Cena com a maior queda de retenção (empate: a primeira). Sem quedas, `null`. */
export function biggestDropScene(drops: RetentionDrop[]): string | null {
  let best: RetentionDrop | null = null;
  for (const drop of drops) {
    if (best === null || drop.drop > best.drop) best = drop;
  }
  return best === null ? null : best.scene_id;
}

/**
 * Curva de retenção (FRONTEND §7; UI-UX §4.7) com um marcador por cena. A cena de maior queda
 * recebe destaque. A tabela e a lista de cenas trazem a mesma informação para teclado e leitor.
 */
export function RetentionChart({ curve, markers, drops }: RetentionChartProps) {
  const reduceMotion = useReducedMotion();
  const [selected, setSelected] = useState<string | null>(null);
  const highlight = biggestDropScene(drops);
  const points = curve.map(([ratio, value]) => ({
    position: Math.round((ratio ?? 0) * 1000) / 10,
    retention: Math.round((value ?? 0) * 1000) / 10,
  }));
  const selectedMarker = markers.find((marker) => marker.scene_id === selected) ?? null;

  return (
    <div className="flex flex-col gap-4">
      <section
        aria-label={t('retention.chart.label')}
        className="rounded-[var(--radius-card)] border border-border bg-surface p-[1.4rem]"
      >
        <div aria-hidden="true" className="h-64 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={points} margin={{ top: 24, right: 16, bottom: 0, left: 0 }}>
              <XAxis
                dataKey="position"
                type="number"
                domain={[0, 100]}
                unit="%"
                stroke="var(--muted)"
                tickLine={false}
              />
              <YAxis domain={[0, 100]} unit="%" stroke="var(--muted)" tickLine={false} width={48} />
              <Tooltip
                formatter={(value) => `${PERCENT.format(Number(value))}%`}
                labelFormatter={(label) =>
                  typeof label === 'number'
                    ? `${t('retention.chart.axis')}: ${label.toFixed(1)}`
                    : ''
                }
                contentStyle={{
                  background: 'var(--surface)',
                  border: '1px solid var(--border)',
                  color: 'var(--text)',
                }}
              />
              {markers.map((marker) => {
                const isHighlight = marker.scene_id === highlight;
                return (
                  <ReferenceLine
                    key={marker.scene_id}
                    x={marker.start_ratio * 100}
                    stroke={isHighlight ? 'var(--warning)' : 'var(--muted)'}
                    strokeDasharray={isHighlight ? undefined : '4 4'}
                    strokeWidth={isHighlight ? 2 : 1}
                    label={{
                      value: `${t('retention.scene')} ${String(marker.index)}`,
                      position: 'top',
                      fill: isHighlight ? 'var(--warning-fg)' : 'var(--muted)',
                      fontSize: 12,
                    }}
                  />
                );
              })}
              <Area
                type="monotone"
                dataKey="retention"
                stroke="var(--chart-2)"
                fill="var(--chart-2)"
                fillOpacity={0.2}
                strokeWidth={2}
                isAnimationActive={!reduceMotion}
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </section>

      <div className="flex flex-col gap-2">
        <p className="text-sm text-muted">{t('retention.markerHint')}</p>
        <ul className="flex flex-wrap gap-2">
          {markers.map((marker) => {
            const drop = drops.find((item) => item.scene_id === marker.scene_id);
            const isHighlight = marker.scene_id === highlight;
            return (
              <li key={marker.scene_id}>
                <button
                  type="button"
                  aria-pressed={selected === marker.scene_id}
                  data-highlight={isHighlight ? 'true' : undefined}
                  onClick={() => {
                    setSelected(marker.scene_id);
                  }}
                  className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text hover:bg-surface-2"
                >
                  {t('retention.scene')} {marker.index}
                  {drop ? ` · ${t('retention.drop')} ${POINTS.format(drop.drop * 100)} pp` : ''}
                  {isHighlight ? ` · ${t('retention.biggestDrop')}` : ''}
                </button>
              </li>
            );
          })}
        </ul>
        {selectedMarker ? (
          <section
            aria-live="polite"
            aria-label={t('retention.narration')}
            className="text-sm text-text"
          >
            <h3 className="font-semibold">
              {t('retention.narration')} {selectedMarker.index}
            </h3>
            <p>{selectedMarker.narration_text || '—'}</p>
          </section>
        ) : null}
      </div>

      <table className="w-full border-collapse text-left text-sm">
        <caption className="mb-2 text-left font-semibold text-text">
          {t('retention.chart.tableCaption')}
        </caption>
        <thead>
          <tr className="border-b border-border">
            <th scope="col" className="px-2 py-2">
              {t('retention.table.scene')}
            </th>
            <th scope="col" className="px-2 py-2">
              {t('retention.table.start')}
            </th>
            <th scope="col" className="px-2 py-2">
              {t('retention.table.atStart')}
            </th>
            <th scope="col" className="px-2 py-2">
              {t('retention.table.atEnd')}
            </th>
            <th scope="col" className="px-2 py-2">
              {t('retention.table.drop')}
            </th>
          </tr>
        </thead>
        <tbody>
          {drops.map((drop) => (
            <tr key={drop.scene_id} className="border-b border-border">
              <td className="px-2 py-2">
                {t('retention.scene')} {drop.index}
                {drop.scene_id === highlight ? ` (${t('retention.biggestDrop')})` : ''}
              </td>
              <td className="px-2 py-2">{PERCENT.format(drop.start_ratio * 100)}%</td>
              <td className="px-2 py-2">{PERCENT.format(drop.retention_at_start * 100)}%</td>
              <td className="px-2 py-2">{PERCENT.format(drop.retention_at_end * 100)}%</td>
              <td className="px-2 py-2">{POINTS.format(drop.drop * 100)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
