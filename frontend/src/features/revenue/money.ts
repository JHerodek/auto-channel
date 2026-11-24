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
