import { describe, expect, it } from 'vitest';

import { isTerminal, readCandidates } from './job';

describe('readCandidates', () => {
  it('entrada desconhecida vira lista vazia', () => {
    for (const result of [null, undefined, 'x', 7, {}, { candidates: 'não é lista' }]) {
      expect(readCandidates(result)).toEqual([]);
    }
  });

  it('lê candidatos válidos e preenche os campos opcionais ausentes', () => {
    expect(
      readCandidates({
        candidates: [
          { external_id: 'e1', preview_url: 'https://x/p.jpg' },
          {
            external_id: 'e2',
            preview_url: 'https://x/q.jpg',
            author: 'Ana',
            page_url: 'https://x/v/2',
            duration_s: 12,
            license: 'CC0',
          },
        ],
      }),
    ).toEqual([
      {
        external_id: 'e1',
        preview_url: 'https://x/p.jpg',
        author: '',
        page_url: '',
        duration_s: 0,
        license: '',
      },
      {
        external_id: 'e2',
        preview_url: 'https://x/q.jpg',
        author: 'Ana',
        page_url: 'https://x/v/2',
        duration_s: 12,
        license: 'CC0',
      },
    ]);
  });

  it('descarta itens que não são objeto ou sem id e prévia em texto', () => {
    expect(
      readCandidates({
        candidates: [null, 'x', { external_id: 1, preview_url: 'u' }, { external_id: 'e' }],
      }),
    ).toEqual([]);
  });

  it('campos opcionais com tipo errado voltam ao padrão', () => {
    const [candidate] = readCandidates({
      candidates: [{ external_id: 'e', preview_url: 'u', author: 3, duration_s: 'longo' }],
    });
    expect(candidate).toMatchObject({ author: '', duration_s: 0 });
  });
});

describe('isTerminal', () => {
  it('só os estados finais do job encerram o acompanhamento', () => {
    for (const status of ['succeeded', 'failed', 'dead', 'cancelled']) {
      expect(isTerminal(status)).toBe(true);
    }
    expect(isTerminal('running')).toBe(false);
    expect(isTerminal(undefined)).toBe(false);
  });
});
