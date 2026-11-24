import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { describe, expect, it, vi } from 'vitest';

import { BulkBar, rejectingCount } from './BulkBar';
import type { Transition } from './dropRules';
import type { ProductionRow } from './ProductionCard';

const TRANSITIONS: Transition[] = [
  { event: 'approve_idea', from: ['IDEA'], to: 'SCRIPTING' },
  { event: 'retry', from: ['FAILED'], to: 'PRODUCING' },
];

function row(id: string, status: string): ProductionRow {
  return {
    id,
    working_title: `Vídeo ${id}`,
    status,
    failed_step: null,
    updated_at: '2026-11-20T10:00:00Z',
  };
}

describe('rejectingCount', () => {
  it('conta as selecionadas que não aceitam o evento', () => {
    const rows = [row('1', 'IDEA'), row('2', 'IDEA'), row('3', 'REVIEW')];
    expect(rejectingCount(rows, 'approve_idea', TRANSITIONS)).toBe(1);
  });

  it('considera todas recusadas quando o evento não existe no mapa', () => {
    expect(rejectingCount([row('1', 'IDEA')], 'archive', TRANSITIONS)).toBe(1);
  });
});

describe('BulkBar', () => {
  it('desabilita a ação que nem todas as selecionadas aceitam e explica quantas', () => {
    const onRun = vi.fn();
    render(
      <BulkBar
        selected={[row('1', 'IDEA'), row('2', 'REVIEW')]}
        transitions={TRANSITIONS}
        busy={false}
        onRun={onRun}
        onClear={vi.fn()}
      />,
    );
    const approve = screen.getByRole('button', { name: 'Aprovar pautas' });
    expect(approve).toBeDisabled();
    expect(screen.getByText('1 não aceitam esta ação')).toBeInTheDocument();
  });

  it('envia o evento quando todas aceitam', async () => {
    const onRun = vi.fn();
    render(
      <BulkBar
        selected={[row('1', 'IDEA'), row('2', 'IDEA')]}
        transitions={TRANSITIONS}
        busy={false}
        onRun={onRun}
        onClear={vi.fn()}
      />,
    );
    await userEvent.click(screen.getByRole('button', { name: 'Aprovar pautas' }));
    expect(onRun).toHaveBeenCalledWith('approve_idea');
  });
});

describe('BulkBar, acessibilidade', () => {
  it('não tem violações de acessibilidade', async () => {
    const { container } = render(
      <BulkBar
        selected={[row('p1', 'IDEA'), row('p2', 'IDEA')]}
        transitions={TRANSITIONS}
        busy={false}
        onRun={vi.fn()}
        onClear={vi.fn()}
      />,
    );
    expect(await axe(container)).toHaveNoViolations();
  });
});
