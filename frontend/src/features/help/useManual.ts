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
export function chapterForPath(pathname: string): Chapter | undefined {
  let best: Chapter | undefined;
  for (const chapter of CHAPTERS) {
    const prefix = chapter.route.endsWith('/') ? chapter.route : `${chapter.route}/`;
    const matches = pathname === chapter.route || pathname.startsWith(prefix);
    if (matches && (!best || chapter.route.length > best.route.length)) best = chapter;
  }
  return best;
}
