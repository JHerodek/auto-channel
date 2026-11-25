import { t } from '@/lib/i18n';

// Dinheiro na tela sem `float` (regra do projeto): valores como string decimal, com 4 casas e
// aritmética em BigInt. O backend faz a conta oficial (`pipeline/fx.py`); aqui é só a prévia.

const SCALE = 10_000n;

export type AmountProblem = 'invalid' | 'decimals';

/**
 * Interpreta o texto digitado. Regras (pt-BR primeiro, pela segurança do dinheiro):
 * - com vírgula, o ponto é separador de milhar e a vírgula é o decimal (`1.234,56` = 1234,56;
 *   `1,234` = 1,234);
 * - sem vírgula, ponto seguido de exatamente 3 dígitos em grupos (`1.234`, `1.234.567`) é lido como
 *   milhar pt-BR (1234), porque quem digita assim quase sempre quer mil e duzentos, não 1,234.
 *   Parte inteira começando em 0 (`0.125`) continua decimal;
 * - qualquer outro ponto é decimal (`250.00`).
 * O diálogo ainda mostra o valor interpretado junto ao campo, para o usuário conferir.
 * Devolve `{ value }` ou `{ problem }` (`decimals` = mais de 4 casas, o limite do backend).
 */
export function parseAmount(raw: string): { value: string } | { problem: AmountProblem } {
  const trimmed = raw.trim();
  let candidate: string;
  if (trimmed.includes(',')) {
    candidate = trimmed.replace(/\./g, '').replace(',', '.');
  } else if (/^[1-9]\d{0,2}(\.\d{3})+$/.test(trimmed)) {
    candidate = trimmed.replace(/\./g, '');
  } else {
    candidate = trimmed;
  }
  if (/^\d+\.\d{5,}$/.test(candidate)) return { problem: 'decimals' };
  if (!/^\d+(\.\d{1,4})?$/.test(candidate)) return { problem: 'invalid' };
  return { value: candidate };
}

/** Valor normalizado (`1234.56`) ou `null` se inválido. Ver `parseAmount` para as regras. */
export function normalizeAmount(raw: string): string | null {
  const parsed = parseAmount(raw);
  return 'value' in parsed ? parsed.value : null;
}

/** Converte uma string decimal normalizada para inteiro em escala de 10^4. */
function toScaled(value: string): bigint {
  const [whole = '0', fraction = ''] = value.split('.');
  return BigInt(whole) * SCALE + BigInt(fraction.padEnd(4, '0'));
}

/** Soma strings decimais (até 4 casas) em BigInt, sem `float`. Lista vazia soma `0.0000`. */
export function sumDecimals(values: readonly string[]): string {
  const total = values.reduce((sum, value) => sum + toScaled(value), 0n);
  const whole = total / SCALE;
  const fraction = (total % SCALE).toString().padStart(4, '0');
  return `${whole.toString()}.${fraction}`;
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

// Exibição em moeda (F4-T10/T12). O padrão é USD (moeda do canal). O número vem do backend como
// string decimal; a conversão para `Number` serve só para formatar, nunca para somar ou arredondar.
// Pendência: o backend ainda não expõe `revenue.display_currency`, então as telas usam USD.
export type DisplayCurrency = 'USD' | 'BRL';

const FORMATTERS = new Map<string, Intl.NumberFormat>();
function currencyFormat(currency: DisplayCurrency, signed: boolean): Intl.NumberFormat {
  const key = `${currency}:${String(signed)}`;
  let format = FORMATTERS.get(key);
  if (!format) {
    format = new Intl.NumberFormat('pt-BR', {
      style: 'currency',
      currency,
      ...(signed ? { signDisplay: 'exceptZero' as const } : {}),
    });
    FORMATTERS.set(key, format);
  }
  return format;
}
const PERCENT = new Intl.NumberFormat('pt-BR', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const PERCENT_SIGNED = new Intl.NumberFormat('pt-BR', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
  signDisplay: 'exceptZero',
});

/** Texto de "sem dados" (valor ausente, diferente de zero). */
export const NO_DATA = t('revenue.card.noData');

/** Valor monetário, como `US$ 15,50`. Sem valor (`null`), "sem dados"; zero continua `US$ 0,00`. */
export function formatUsd(
  value: string | null | undefined,
  currency: DisplayCurrency = 'USD',
): string {
  if (value === null || value === undefined) return NO_DATA;
  return currencyFormat(currency, false).format(Number(value));
}

/** Valor com sinal explícito e o sinal de menos tipográfico (`−`), nunca só a cor. */
export function formatSignedUsd(value: string, currency: DisplayCurrency = 'USD'): string {
  return currencyFormat(currency, true).format(Number(value)).replace('-', '−');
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
