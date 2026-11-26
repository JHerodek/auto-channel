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
      <figure aria-label="Curva de retenção por cena" className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 16, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
            <XAxis
              dataKey="x"
              type="number"
              domain={[0, 1]}
              tickFormatter={(v: number) => PERCENT.format(v)}
              stroke="var(--muted)"
            />
            <YAxis
              domain={[0, 1]}
              tickFormatter={(v: number) => PERCENT.format(v)}
              stroke="var(--muted)"
            />
            <Tooltip formatter={(value) => PERCENT.format(Number(value))} />
            <Area
              type="monotone"
              dataKey="retention"
              name="Retenção"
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
                  value: `Cena ${String(marker.index)}`,
                  position: 'top',
                  fill: 'var(--text)',
                }}
              />
            ))}
          </AreaChart>
        </ResponsiveContainer>
      </figure>

      <ul className="flex flex-wrap gap-2" aria-label="Cenas da curva">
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
                Cena {drop.index}: queda de {PERCENT.format(drop.drop)}
                {isWorst ? ' (maior queda)' : ''}
              </button>
            </li>
          );
        })}
      </ul>

      {chosen ? (
        <p className="rounded-[var(--radius-card)] border border-border bg-surface p-3 text-sm text-text">
          <span className="font-semibold">Cena {chosen.index}:</span>{' '}
          {chosen.narration || 'sem narração registrada'}
        </p>
      ) : null}

      <table className="sr-only">
        <caption>Retenção por cena</caption>
        <thead>
          <tr>
            <th scope="col">Cena</th>
            <th scope="col">Retenção no início</th>
            <th scope="col">Retenção no fim</th>
          </tr>
        </thead>
        <tbody>
          {drops.map((drop) => (
            <tr key={drop.scene_id}>
              <td>Cena {drop.index}</td>
              <td>{PERCENT.format(drop.retention_at_start)}</td>
              <td>{PERCENT.format(drop.retention_at_end)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
