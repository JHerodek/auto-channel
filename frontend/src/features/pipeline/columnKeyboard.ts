import { defaultKeyboardCoordinateGetter } from '@dnd-kit/core';
import type { KeyboardCoordinateGetter } from '@dnd-kit/core';

import { COLUMN_IDS } from './columns';

export interface ColumnBox {
  id: string;
  left: number;
  width: number;
}

/**
 * Coluna vizinha (direita = 1, esquerda = -1) pela posição horizontal. Sem coluna sobre o cartão,
 * começa pela primeira. Devolve `null` nas bordas. Função pura, sem I/O.
 */
export function neighbourColumn(
  boxes: readonly ColumnBox[],
  overId: string | undefined,
  direction: 1 | -1,
): ColumnBox | null {
  const ordered = [...boxes].sort((a, b) => a.left - b.left);
  const index = ordered.findIndex((box) => box.id === overId);
  const target = index === -1 ? 0 : index + direction;
  return ordered[target] ?? null;
}

/** Setas esquerda e direita saltam de coluna em coluna; as demais teclas seguem o padrão do dnd-kit. */
export const columnKeyboardCoordinates: KeyboardCoordinateGetter = (event, args) => {
  if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') {
    return defaultKeyboardCoordinateGetter(event, args);
  }
  const boxes: ColumnBox[] = [];
  for (const id of COLUMN_IDS) {
    const rect = args.context.droppableRects.get(id);
    if (rect) boxes.push({ id, left: rect.left, width: rect.width });
  }
  const over = args.context.over ? String(args.context.over.id) : undefined;
  const target = neighbourColumn(boxes, over, event.key === 'ArrowRight' ? 1 : -1);
  if (!target) return undefined;
  return { x: target.left + target.width / 2, y: args.currentCoordinates.y };
};
