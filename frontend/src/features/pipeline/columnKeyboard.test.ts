import { defaultKeyboardCoordinateGetter } from '@dnd-kit/core';
import { describe, expect, it } from 'vitest';

import { columnKeyboardCoordinates, neighbourColumn } from './columnKeyboard';

const BOXES = [
  { id: 'ideas', left: 0, width: 200 },
  { id: 'script', left: 220, width: 200 },
  { id: 'production', left: 440, width: 200 },
];

describe('neighbourColumn', () => {
  it('vai para a coluna da direita e da esquerda', () => {
    expect(neighbourColumn(BOXES, 'ideas', 1)?.id).toBe('script');
    expect(neighbourColumn(BOXES, 'script', -1)?.id).toBe('ideas');
  });

  it('não sai das bordas', () => {
    expect(neighbourColumn(BOXES, 'production', 1)).toBeNull();
    expect(neighbourColumn(BOXES, 'ideas', -1)).toBeNull();
  });

  it('sem coluna sob o cartão, começa pela primeira', () => {
    expect(neighbourColumn(BOXES, undefined, 1)?.id).toBe('ideas');
  });
});

describe('columnKeyboardCoordinates', () => {
  const args = {
    active: 'card-1',
    currentCoordinates: { x: 10, y: 20 },
    context: { droppableRects: new Map(), over: null },
  } as unknown as Parameters<typeof columnKeyboardCoordinates>[1];

  it('deixa as demais setas para o padrão do dnd-kit', () => {
    const event = new KeyboardEvent('keydown', { key: 'ArrowDown' });
    expect(columnKeyboardCoordinates(event, args)).toEqual(
      defaultKeyboardCoordinateGetter(event, args),
    );
  });

  it('não move quando não há coluna vizinha', () => {
    const event = new KeyboardEvent('keydown', { key: 'ArrowRight' });
    expect(columnKeyboardCoordinates(event, args)).toBeUndefined();
  });
});
