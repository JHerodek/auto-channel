/** Texto de um valor de configuração, sem `String()` de objetos (vira '' em vez de [object Object]). */
export function valueText(value: unknown): string {
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  return '';
}

/** URL de uma entrada de `fetch` (string, URL ou Request). */
export function urlOf(input: RequestInfo | URL): string {
  if (typeof input === 'string') return input;
  if (input instanceof URL) return input.href;
  return input.url;
}
