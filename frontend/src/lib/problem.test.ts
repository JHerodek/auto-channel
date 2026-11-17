import { describe, expect, it } from 'vitest';

import { ProblemError, throwIfProblem } from '@/lib/problem';
import { urlOf, valueText } from '@/lib/text';

describe('problem', () => {
  it('usa o título do problema como mensagem', () => {
    const error = new ProblemError({ title: 'Projeto não encontrado' });
    expect(error.message).toBe('Projeto não encontrado');
    expect(error.problem).toEqual({ title: 'Projeto não encontrado' });
  });

  it('usa mensagem genérica quando o problema não tem título', () => {
    expect(new ProblemError(null).message).toBe('Falha na requisição');
  });

  it('throwIfProblem só lança quando há erro', () => {
    expect(() => {
      throwIfProblem(undefined);
    }).not.toThrow();
    expect(() => {
      throwIfProblem({ title: 'x' });
    }).toThrow(ProblemError);
  });
});

describe('text', () => {
  it('valueText converte primitivos e ignora objetos', () => {
    expect(valueText('a')).toBe('a');
    expect(valueText(0.5)).toBe('0.5');
    expect(valueText(true)).toBe('true');
    expect(valueText({ x: 1 })).toBe('');
  });

  it('urlOf aceita string, URL e Request', () => {
    expect(urlOf('/a')).toBe('/a');
    expect(urlOf(new URL('http://h/b'))).toBe('http://h/b');
    expect(urlOf(new Request('http://h/c'))).toBe('http://h/c');
  });
});
