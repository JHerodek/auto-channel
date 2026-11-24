// Dinheiro na tela sem `float` (regra do projeto): valores como string decimal, com 4 casas e
// aritmética em BigInt. O backend faz a conta oficial (`pipeline/fx.py`); aqui é só a prévia.

const SCALE = 10_000n;

/** Lê um valor digitado em pt-BR (`1.234,56`) ou com ponto (`250.00`). Devolve `null` se inválido. */
export function normalizeAmount(raw: string): string | null {
  const trimmed = raw.trim();
  const candidate = trimmed.includes(',') ? trimmed.replace(/\./g, '').replace(',', '.') : trimmed;
  if (!/^\d+(\.\d{1,4})?$/.test(candidate)) return null;
  return candidate;
}

/** Converte uma string decimal normalizada para inteiro em escala de 10^4. */
function toScaled(value: string): bigint {
  const [whole = '0', fraction = ''] = value.split('.');
  return BigInt(whole) * SCALE + BigInt(fraction.padEnd(4, '0'));
}

/**
 * Prévia em USD: `amount / rate`, arredondada para 4 casas com meio-par (igual ao backend).
 * Devolve `null` se a taxa não for positiva.
 */
export function previewUsd(amount: string, rate: string): string | null {
  const a = toScaled(amount);
  const r = toScaled(rate);
  if (r <= 0n) return null;
  const numerator = a * SCALE;
  let quotient = numerator / r;
  const remainder = numerator % r;
  const twice = remainder * 2n;
  if (twice > r || (twice === r && quotient % 2n === 1n)) quotient += 1n;
  const whole = quotient / SCALE;
  const fraction = (quotient % SCALE).toString().padStart(4, '0');
  return `${whole.toString()}.${fraction}`;
}

// Exibição em USD (moeda do canal, F4-T10/T12). O número vem do backend como string decimal; a
// conversão para `Number` serve só para formatar, nunca para somar ou arredondar dinheiro.
const USD = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'USD' });
const USD_SIGNED = new Intl.NumberFormat('pt-BR', {
  style: 'currency',
  currency: 'USD',
  signDisplay: 'exceptZero',
});
const PERCENT = new Intl.NumberFormat('pt-BR', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const PERCENT_SIGNED = new Intl.NumberFormat('pt-BR', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
  signDisplay: 'exceptZero',
});

/** Valor em USD, como `US$ 15,50`. Sem valor (`null`), `—`. */
export function formatUsd(value: string | null | undefined): string {
  if (value === null || value === undefined) return '—';
  return USD.format(Number(value));
}

/** Valor com sinal explícito e o sinal de menos tipográfico (`−`), nunca só a cor. */
export function formatSignedUsd(value: string): string {
  return USD_SIGNED.format(Number(value)).replace('-', '−');
}

/**
 * Porcentagem já em pontos (`76.5` vira `76,5%`). Com `signed`, mostra `+` e `−` como texto
 * (usado na margem, que pode ser negativa).
 */
export function formatPct(value: string | null | undefined, signed = false): string {
  if (value === null || value === undefined) return '—';
  const formatter = signed ? PERCENT_SIGNED : PERCENT;
  return `${formatter.format(Number(value)).replace('-', '−')}%`;
}
