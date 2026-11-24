import { describe, expect, it } from 'vitest';

import { canDrop, dropOutcome } from './dropRules';
import type { Transition } from './dropRules';

const TRANSITIONS: Transition[] = [
  { event: 'approve_idea', from: ['IDEA'], to: 'SCRIPTING' },
  { event: 'approve_script', from: ['SCRIPT_REVIEW'], to: 'PRODUCING' },
  { event: 'approve_review', from: ['REVIEW'], to: 'SCHEDULED' },
  { event: 'publish', from: ['SCHEDULED'], to: 'PUBLISHED' },
];

describe('canDrop', () => {
  it.each([
    ['IDEA', 'script', true, 'approve_idea'],
    ['SCRIPT_REVIEW', 'production', true, 'approve_script'],
    ['REVIEW', 'scheduled', true, 'approve_review'],
  ])('aceita %s -> %s pela transição %s', (from, column, ok, event) => {
    const result = canDrop(from, column as never, TRANSITIONS);
    expect(result).toEqual({ ok, event });
  });

  it('recusa voltar para uma coluna anterior, com motivo', () => {
    const result = canDrop('REVIEW', 'production', TRANSITIONS);
    expect(result).toEqual({ ok: false, reason: 'Não é possível voltar para Produção' });
  });

  it('recusa pular direto para Publicado sem passar por agendado', () => {
    const result = canDrop('IDEA', 'published', TRANSITIONS);
    expect(result.ok).toBe(false);
  });

  it('recusa soltar na mesma coluna', () => {
    const result = canDrop('IDEA', 'ideas', TRANSITIONS);
    expect(result.ok).toBe(false);
  });
});

describe('dropOutcome (o que o arrasto faz)', () => {
  const transitions = [{ event: 'approve_idea', from: ['IDEA'], to: 'SCRIPTING' }];

  it('uma coluna válida vira move com o evento, que é o único caminho que chama a API', () => {
    expect(dropOutcome('IDEA', 'script', transitions)).toEqual({
      type: 'move',
      event: 'approve_idea',
    });
  });

  it('uma coluna inválida vira rejected com o motivo, sem evento', () => {
    const outcome = dropOutcome('SCRIPT_REVIEW', 'ideas', transitions);
    expect(outcome.type).toBe('rejected');
    expect(outcome).toHaveProperty('reason');
  });
});
