// Período do Analytics: `?range=7d|28d|90d` na URL (FRONTEND §8). Datas são dias do calendário UTC.
export const RANGES = {
  '7d': 7,
  '28d': 28,
  '90d': 90,
} as const;

export type RangeKey = keyof typeof RANGES;

const DEFAULT_RANGE: RangeKey = '28d';

/** Faixa da URL; valor desconhecido ou ausente cai no padrão (28 dias). */
export function parseRange(value: string | null): RangeKey {
  return value !== null && value in RANGES ? (value as RangeKey) : DEFAULT_RANGE;
}

/** Datas `YYYY-MM-DD` (inclusivas) da faixa, terminando hoje (UTC). */
export function rangeDates(range: RangeKey, now: Date): { from: string; to: string } {
  const end = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
  const start = end - (RANGES[range] - 1) * 86_400_000;
  return { from: isoDay(start), to: isoDay(end) };
}

function isoDay(epochMs: number): string {
  return new Date(epochMs).toISOString().slice(0, 10);
}
