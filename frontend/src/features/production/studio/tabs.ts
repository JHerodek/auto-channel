// Abas do Estúdio (UI-UX, Estúdio da Produção). A aba fica na URL: ?tab=script|voice|…
export const STUDIO_TABS = [
  'script',
  'voice',
  'scenes',
  'editor',
  'shorts',
  'storyboard',
  'thumbnails',
  'seo',
  'compliance',
  'history',
] as const;

export type StudioTab = (typeof STUDIO_TABS)[number];

/** Aba da URL; valor desconhecido ou ausente cai em Roteiro. */
export function parseTab(value: string | null): StudioTab {
  return (STUDIO_TABS as readonly string[]).includes(value ?? '') ? (value as StudioTab) : 'script';
}
