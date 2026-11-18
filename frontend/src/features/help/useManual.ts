import MiniSearch from 'minisearch';

import manualData from '@/generated/manual.json';

export interface Chapter {
  id: string;
  title: string;
  route: string;
  order: number;
  markdown: string;
}

export interface SearchHit {
  id: string;
  title: string;
  route: string;
}

const SEARCH_FIELDS = ['title', 'text'];
const STORE_FIELDS = ['id', 'title', 'route'];

/** Capítulos ordenados e o índice de busca offline, gerados em build (ADR-018). */
export const CHAPTERS: Chapter[] = [...(manualData.chapters as Chapter[])].sort(
  (a, b) => a.order - b.order,
);

const index = MiniSearch.loadJSON<SearchHit>(JSON.stringify(manualData.searchIndex), {
  fields: SEARCH_FIELDS,
  storeFields: STORE_FIELDS,
});

export function searchChapters(query: string): SearchHit[] {
  const term = query.trim();
  if (!term) return [];
  // Os campos guardados chegam como `any` do MiniSearch; cada um é conferido aqui.
  const asText = (value: unknown): string => (typeof value === 'string' ? value : '');
  return index
    .search(term)
    .map((hit) => ({ id: asText(hit.id), title: asText(hit.title), route: asText(hit.route) }));
}

/** Capítulo da tela atual: o de rota mais longa que é prefixo do caminho; sem casamento, nenhum. */
/**
 * A rota de um capítulo cobre a própria rota e tudo abaixo dela. Segmentos `:param` (como
 * `:slug` e `:id`) casam com qualquer valor não vazio; o resto casa literalmente.
 */
export function routeCovers(route: string, pathname: string): boolean {
  // A raiz é o capítulo de fallback: cobre qualquer tela que não tenha capítulo próprio.
  if (route === '/') return true;
  const pattern = route.split('/');
  const actual = pathname.split('/');
  if (actual.length < pattern.length) return false;
  return pattern.every((segment, index) =>
    segment.startsWith(':') ? (actual[index] ?? '') !== '' : segment === actual[index],
  );
}

export function chapterForPath(pathname: string): Chapter | undefined {
  let best: Chapter | undefined;
  for (const chapter of CHAPTERS) {
    if (!routeCovers(chapter.route, pathname)) continue;
    // Entre capítulos que cobrem a rota, vence o mais específico (rota mais longa).
    if (!best || chapter.route.length > best.route.length) best = chapter;
  }
  return best;
}
