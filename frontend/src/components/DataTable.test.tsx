import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { DataTable } from '@/components/DataTable';

const rows = [
  { id: '1', name: 'Alfa' },
  { id: '2', name: 'Beta' },
];

describe('DataTable', () => {
  it('dispara onSortChange ao clicar no cabeçalho ordenável', () => {
    const onSortChange = vi.fn();
    render(
      <DataTable
        columns={[{ key: 'name', header: 'Nome', sortable: true, render: (r) => r.name }]}
        rows={rows}
        rowKey={(r) => r.id}
        onSortChange={onSortChange}
        emptyState={<p>vazio</p>}
      />,
    );

    fireEvent.click(screen.getAllByRole('button', { name: 'Nome' })[0] as HTMLElement);

    expect(onSortChange).toHaveBeenCalledWith({ key: 'name', direction: 'asc' });
  });

  it('marca aria-sort na coluna ordenada', () => {
    render(
      <DataTable
        columns={[{ key: 'name', header: 'Nome', sortable: true, render: (r) => r.name }]}
        rows={rows}
        rowKey={(r) => r.id}
        sort={{ key: 'name', direction: 'desc' }}
        emptyState={<p>vazio</p>}
      />,
    );

    expect(screen.getAllByRole('columnheader')[0]).toHaveAttribute('aria-sort', 'descending');
  });

  it('mostra o estado vazio quando não há linhas', () => {
    render(
      <DataTable
        columns={[{ key: 'name', header: 'Nome', render: (r) => r.name }]}
        rows={[] as { id: string; name: string }[]}
        rowKey={(r) => r.id}
        emptyState={<p>nada aqui</p>}
      />,
    );

    expect(screen.getByText('nada aqui')).toBeInTheDocument();
  });

  it('clicar de novo na mesma coluna inverte a ordenação para descendente', () => {
    const onSortChange = vi.fn();
    render(
      <DataTable
        columns={[{ key: 'name', header: 'Nome', sortable: true, render: (r) => r.name }]}
        rows={rows}
        rowKey={(r) => r.id}
        sort={{ key: 'name', direction: 'asc' }}
        onSortChange={onSortChange}
        emptyState={<p>vazio</p>}
      />,
    );

    fireEvent.click(screen.getAllByRole('button', { name: /Nome/ })[0] as HTMLElement);

    expect(onSortChange).toHaveBeenCalledWith({ key: 'name', direction: 'desc' });
  });
});
