import { t } from '@/lib/i18n';
import { valueText } from '@/lib/text';

/** Valores editados na tela: texto para número e texto, booleano para caixa de seleção. */
export type Draft = Record<string, string | boolean>;

export type Values = Record<string, unknown>;

/**
 * Limites locais de requisições do namespace `ai`: inteiro >= 1; vazio = sem limite local (null).
 * O valor pode ser `null` na configuração, então o tipo do controle não vem do valor atual.
 */
export const LIMIT_FIELDS: ReadonlySet<string> = new Set(['rpm', 'rpd']);

export function toDraftValue(value: unknown): string | boolean {
  return typeof value === 'boolean' ? value : valueText(value);
}

/**
 * Converte o rascunho de volta ao tipo do valor original (número, booleano ou texto).
 * Número inválido ou vazio vira erro do campo, em vez de virar 0 ou texto na configuração.
 */
export function convertDraft(
  original: Values,
  draft: Draft,
): { payload: Values; errors: Record<string, string> } {
  const payload: Values = {};
  const errors: Record<string, string> = {};
  for (const [key, raw] of Object.entries(draft)) {
    const reference = original[key];
    if (LIMIT_FIELDS.has(key)) {
      const text = String(raw).trim();
      const parsed = Number(text);
      if (text === '') payload[key] = null;
      else if (!Number.isInteger(parsed) || parsed < 1) errors[key] = t('settings.invalidLimit');
      else payload[key] = parsed;
    } else if (typeof reference === 'number') {
      const text = String(raw).trim();
      const parsed = Number(text);
      if (text === '' || !Number.isFinite(parsed)) errors[key] = t('settings.invalidNumber');
      else payload[key] = parsed;
    } else if (typeof reference === 'boolean') {
      payload[key] = Boolean(raw);
    } else {
      payload[key] = String(raw);
    }
  }
  return { payload, errors };
}
