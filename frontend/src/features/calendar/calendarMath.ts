import { zonedToUtc } from '@/lib/zoned';

// Funções puras do calendário: datas e horas sempre no fuso do projeto (Intl), instantes em UTC.

/** Partes de um instante no fuso dado. */
function partsIn(
  iso: string,
  timeZone: string,
): Record<'year' | 'month' | 'day' | 'hour' | 'minute', string> {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(new Date(iso));
  const get = (type: string) => parts.find((part) => part.type === type)?.value ?? '00';
  return {
    year: get('year'),
    month: get('month'),
    day: get('day'),
    hour: get('hour'),
    minute: get('minute'),
  };
}

/** Dia no fuso do projeto, como `AAAA-MM-DD`. */
export function dayKey(iso: string, timeZone: string): string {
  const p = partsIn(iso, timeZone);
  return `${p.year}-${p.month}-${p.day}`;
}

/** Hora do dia no fuso do projeto, como `HH:mm`. */
export function timeLabel(iso: string, timeZone: string): string {
  const p = partsIn(iso, timeZone);
  return `${p.hour}:${p.minute}`;
}

/** Intervalo `from`/`to` (datas) de um mês, para a consulta do calendário. */
export function monthRange(year: number, month: number): { from: string; to: string } {
  const pad = (value: number) => String(value).padStart(2, '0');
  const lastDay = new Date(Date.UTC(year, month, 0)).getUTCDate();
  return {
    from: `${String(year)}-${pad(month)}-01`,
    to: `${String(year)}-${pad(month)}-${pad(lastDay)}`,
  };
}

/** Dias da grade de um mês (6 semanas, começando na segunda-feira), como `AAAA-MM-DD`. */
export function monthGrid(year: number, month: number): string[] {
  const first = new Date(Date.UTC(year, month - 1, 1));
  const start = new Date(first);
  // getUTCDay(): 0 = domingo; a semana começa na segunda, então domingo recua 6 dias.
  start.setUTCDate(first.getUTCDate() - ((first.getUTCDay() + 6) % 7));
  const days: string[] = [];
  for (let i = 0; i < 42; i += 1) {
    const day = new Date(start);
    day.setUTCDate(start.getUTCDate() + i);
    days.push(day.toISOString().slice(0, 10));
  }
  return days;
}

/**
 * Novo instante (UTC) para o mesmo horário de parede, no dia `targetDay`, no fuso do projeto.
 * Ex.: 15:00 de 01/12 em São Paulo, movido para 03/12, vira 15:00 de 03/12 em São Paulo.
 */
export function rescheduleTo(iso: string, targetDay: string, timeZone: string): string {
  const hhmm = timeLabel(iso, timeZone);
  return zonedToUtc(`${targetDay}T${hhmm}`, timeZone).toISOString();
}

/** Ano e mês (1 a 12) do dia `AAAA-MM-DD`. */
export function yearMonthOf(day: string): { year: number; month: number } {
  return { year: Number(day.slice(0, 4)), month: Number(day.slice(5, 7)) };
}

/** Janela de horário do dia (`HH:mm`), no fuso do projeto. */
export interface TimeWindow {
  start: string;
  end: string;
}

/** O horário `HH:mm` cai numa das janelas? Início inclusivo, fim exclusivo. */
export function inWindow(time: string, windows: TimeWindow[]): boolean {
  return windows.some((slot) => time >= slot.start && time < slot.end);
}

/** O instante já passou? (Fora do componente: `Date.now` é impuro.) */
export function isInPast(iso: string): boolean {
  return new Date(iso).getTime() <= Date.now();
}
