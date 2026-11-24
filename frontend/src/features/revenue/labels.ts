// Rótulos pt-BR das fontes e dos fluxos de receita (catálogo em locales/pt-BR.json).
import { t } from '@/lib/i18n';

/** Rótulo de uma fonte (`youtube_api`, `studio_csv`, `manual`); chave desconhecida volta crua. */
export function sourceLabel(source: string): string {
  const key = `revenue.source.${source}`;
  const text = t(key);
  return text === key ? source : text;
}

/** Rótulo de um fluxo (`ads`, `affiliate`…); chave desconhecida volta crua. */
export function streamLabel(stream: string): string {
  const key = `revenue.stream.${stream}`;
  const text = t(key);
  return text === key ? stream : text;
}

/** Cor do gráfico para a posição `index`, por token (`--chart-1` a `--chart-5`, em ciclo). */
export function chartColor(index: number): string {
  return `var(--chart-${String((index % 5) + 1)})`;
}
