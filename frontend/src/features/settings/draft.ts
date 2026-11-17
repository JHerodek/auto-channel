import { t } from '@/lib/i18n';
import { valueText } from '@/lib/text';

/** Valores editados na tela: texto para número e texto, booleano para caixa de seleção. */
export type Draft = Record<string, string | boolean>;

export type Values = Record<string, unknown>;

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
    if (typeof reference === 'number') {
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
