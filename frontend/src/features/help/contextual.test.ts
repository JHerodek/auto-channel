import { describe, expect, it } from 'vitest';

import { chapterForPath } from './useManual';

// Ajuda contextual (F3-T28, passo 3): `?`/F1 abre o capítulo da rota atual, inclusive nas novas.
describe('contextual help for the F3 routes', () => {
  it.each([
    ['/p/canal/production/abc', 'producao'],
    ['/p/canal/engagement', 'comentarios'],
    ['/p/canal/calendar', 'esteira-calendario'],
  ])('%s opens a chapter', (path) => {
    expect(chapterForPath(path)).toBeDefined();
  });
});
