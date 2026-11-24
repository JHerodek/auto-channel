import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { ListView } from './ListView';
import type { ProductionRow } from './ProductionCard';

const ROWS: ProductionRow[] = [
  {
    id: 'a',
    working_title: 'Alfa',
    status: 'IDEA',
    failed_step: null,
    updated_at: '2026-11-20T10:00:00Z',
  },
  {
    id: 'b',
    working_title: 'Beta',
    status: 'REVIEW',
    failed_step: null,
    updated_at: '2026-11-21T10:00:00Z',
  },
];

function renderList(selected: Set<string> = new Set(), onToggle = vi.fn()) {
  return render(
    <ListView
      productions={ROWS}
      selected={selected}
      onToggle={onToggle}
      onToggleAll={vi.fn()}
      onOpen={vi.fn()}
    />,
  );
}

describe('ListView', () => {
  it('marca uma produção pela caixa de seleção (alternativa sem arrastar)', async () => {
    const onToggle = vi.fn();
    renderList(new Set(), onToggle);
    await userEvent.click(screen.getByRole('checkbox', { name: 'Selecionar: Alfa' }));
    expect(onToggle).toHaveBeenCalledWith('a');
  });

  it('filtra por estado', async () => {
    renderList();
    await userEvent.selectOptions(screen.getByLabelText('Estado'), 'REVIEW');
    expect(screen.getByText('Beta')).toBeInTheDocument();
    expect(screen.queryByText('Alfa')).not.toBeInTheDocument();
  });

  it('ordena pelo título com aria-sort', async () => {
    renderList();
    const header = screen.getByRole('columnheader', { name: /Título/ });
    await userEvent.click(screen.getByRole('button', { name: 'Título' }));
    expect(header).toHaveAttribute('aria-sort', 'ascending');
  });

  it('mostra a direção da ordenação em texto, não só em aria-sort', async () => {
    renderList();
    await userEvent.click(screen.getByRole('button', { name: /Título/ }));
    expect(screen.getByText('crescente')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Título/ }));
    expect(screen.getByText('decrescente')).toBeInTheDocument();
  });
});
