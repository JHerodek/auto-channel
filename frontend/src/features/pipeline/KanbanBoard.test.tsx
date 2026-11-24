import { render, screen } from '@testing-library/react';
import type { ReactNode } from 'react';
import { useEffect } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import { KanbanBoard } from './KanbanBoard';
import type { Transition } from './dropRules';
import type { ProductionRow } from './ProductionCard';

// Simula um arrasto já em curso: o contexto começa com o cartão `a` e cada coluna está sob ele.
vi.mock('@dnd-kit/core', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@dnd-kit/core')>();
  return {
    ...actual,
    DndContext: ({
      children,
      onDragStart,
    }: {
      children: ReactNode;
      onDragStart: (event: { active: { id: string } }) => void;
    }) => {
      useEffect(() => {
        onDragStart({ active: { id: 'a' } });
      }, [onDragStart]);
      return <>{children}</>;
    },
    useDroppable: () => ({ setNodeRef: () => undefined, isOver: true }),
  };
});

const TRANSITIONS: Transition[] = [{ event: 'approve_idea', from: ['IDEA'], to: 'SCRIPTING' }];

const ROWS: ProductionRow[] = [
  {
    id: 'a',
    working_title: 'Alfa',
    status: 'IDEA',
    failed_step: null,
    updated_at: '2026-11-20T10:00:00Z',
  },
];

describe('KanbanBoard, zona recusada durante o arrasto', () => {
  it('mostra o motivo em texto nas colunas em que o cartão não pode cair', () => {
    render(
      <MemoryRouter>
        <KanbanBoard
          productions={ROWS}
          slug="canal"
          jobsByProduction={new Map()}
          busy={false}
          transitions={TRANSITIONS}
          onAction={vi.fn()}
          onMove={vi.fn()}
          onRejected={vi.fn()}
        />
      </MemoryRouter>,
    );

    // Sob o cartão em IDEA, as colunas que a máquina de estados não aceita mostram o motivo.
    expect(screen.getAllByText(/Não permitido: /).length).toBeGreaterThan(0);
  });
});
