// Textos da interface (pt-BR). Chaves planas; o catálogo fica em src/locales/pt-BR.json.
import catalog from '@/locales/pt-BR.json';

type Catalog = Record<string, string>;

export function t(key: string): string {
  return (catalog as Catalog)[key] ?? key;
}
