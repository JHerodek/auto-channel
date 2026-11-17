import { describe, expect, it } from 'vitest';

import { t } from '@/lib/i18n';

describe('t', () => {
  it('devolve o texto do catálogo pt-BR', () => {
    expect(t('nav.queue')).toBe('Fila');
  });

  it('devolve a própria chave quando não existe no catálogo', () => {
    expect(t('chave.inexistente')).toBe('chave.inexistente');
  });
});
