// Períodos do painel de receita. As datas são calculadas no fuso do projeto (não no do navegador),
// no formato AAAA-MM-DD que a API espera. Funções puras: "hoje" entra por parâmetro.

export const PERIOD_KEYS = ['month', 'quarter', 'year'] as const;
export type PeriodKey = (typeof PERIOD_KEYS)[number];

/** Data de hoje (AAAA-MM-DD) no fuso informado. */
export function todayIn(timezone: string, now: Date = new Date()): string {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: timezone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(now);
}

/** Soma dias a uma data AAAA-MM-DD (aritmética em UTC, sem horário de verão). */
export function addDays(isoDate: string, delta: number): string {
  const [year = 0, month = 1, day = 1] = isoDate.split('-').map(Number);
  const date = new Date(Date.UTC(year, month - 1, day + delta));
  return date.toISOString().slice(0, 10);
}

/** Primeiro dia do mês que está `months` meses antes do mês de `isoDate`. */
function monthsBackStart(isoDate: string, months: number): string {
  const [year = 0, month = 1] = isoDate.split('-').map(Number);
  const index = year * 12 + (month - 1) - months;
  const y = Math.floor(index / 12);
  const m = (index % 12) + 1;
  return `${String(y).padStart(4, '0')}-${String(m).padStart(2, '0')}-01`;
}

/** Período do preset, terminando hoje: mês corrente, 90 dias ou 12 meses. */
export function periodFor(key: PeriodKey, today: string): { from: string; to: string } {
  if (key === 'quarter') return { from: addDays(today, -89), to: today };
  if (key === 'year') return { from: monthsBackStart(today, 11), to: today };
  return { from: `${today.slice(0, 8)}01`, to: today };
}
