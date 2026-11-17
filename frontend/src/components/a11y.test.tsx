import { fireEvent, render, screen } from '@testing-library/react';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { ConfirmDialog } from '@/components/ConfirmDialog';
import { DataTable } from '@/components/DataTable';

function Opener({ requireText }: { requireText?: string }) {
  const [open, setOpen] = useState(false);
  const [renders, setRenders] = useState(0);
  return (
    <>
      <button
        type="button"
        onClick={() => {
          setOpen(true);
        }}
      >
        abrir
      </button>
      <button
        type="button"
        onClick={() => {
          setRenders(renders + 1);
        }}
      >
        re-renderizar {renders}
      </button>
      <ConfirmDialog
        open={open}
        title="Excluir"
        description="Sem volta."
        confirmLabel="Excluir"
        requireText={requireText}
        onConfirm={() => {
          setOpen(false);
        }}
        onCancel={() => {
          setOpen(false);
        }}
      />
    </>
  );
}

describe('ConfirmDialog, foco e teclado', () => {
  it('com texto de confirmação, o foco vai para o campo', () => {
    render(<Opener requireText="canal-x" />);

    fireEvent.click(screen.getByRole('button', { name: 'abrir' }));

    expect(screen.getByRole('textbox')).toHaveFocus();
  });

  it('sem texto de confirmação, o foco vai para o botão seguro (Cancelar)', () => {
    render(<Opener />);

    fireEvent.click(screen.getByRole('button', { name: 'abrir' }));

    expect(screen.getByRole('button', { name: 'Cancelar' })).toHaveFocus();
  });

  it('o foco volta ao gatilho depois de fechar com Esc', () => {
    render(<Opener />);
    const trigger = screen.getByRole('button', { name: 'abrir' });
    trigger.focus();

    fireEvent.click(trigger);
    fireEvent.keyDown(document, { key: 'Escape' });

    expect(screen.queryByRole('dialog')).toBeNull();
    expect(trigger).toHaveFocus();
  });

  it('o texto digitado não sobra quando o diálogo é aberto de novo', () => {
    render(<Opener requireText="canal-x" />);
    fireEvent.click(screen.getByRole('button', { name: 'abrir' }));
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'canal-x' } });
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));

    fireEvent.click(screen.getByRole('button', { name: 'abrir' }));

    expect(screen.getByRole('textbox')).toHaveValue('');
    expect(screen.getByRole('button', { name: 'Excluir' })).toBeDisabled();
  });

  it('re-renderizar o pai com o diálogo aberto não rouba o foco de quem digita', () => {
    render(<Opener requireText="canal-x" />);
    fireEvent.click(screen.getByRole('button', { name: 'abrir' }));
    const field = screen.getByRole('textbox');
    fireEvent.change(field, { target: { value: 'can' } });

    fireEvent.click(screen.getByRole('button', { name: /re-renderizar/ }));

    expect(screen.getByRole('textbox')).toHaveValue('can');
  });

  it('o Esc do diálogo não chega aos outros ouvintes do documento', () => {
    const outside = vi.fn();
    document.addEventListener('keydown', outside);
    render(<Opener />);
    fireEvent.click(screen.getByRole('button', { name: 'abrir' }));

    fireEvent.keyDown(document, { key: 'Escape' });

    expect(outside).not.toHaveBeenCalled();
    document.removeEventListener('keydown', outside);
  });

  it('Tab no último botão volta ao primeiro (foco preso)', () => {
    render(<Opener />);
    fireEvent.click(screen.getByRole('button', { name: 'abrir' }));
    const confirm = screen.getByRole('button', { name: 'Excluir' });
    confirm.focus();

    fireEvent.keyDown(document, { key: 'Tab' });

    expect(screen.getByRole('button', { name: 'Cancelar' })).toHaveFocus();
  });
});

describe('DataTable, nome acessível', () => {
  it('a tabela e a lista de cartões levam o nome informado', () => {
    render(
      <DataTable
        label="Jobs da fila"
        columns={[{ key: 'n', header: 'Nome', render: (row: { n: string }) => row.n }]}
        rows={[{ n: 'a' }]}
        rowKey={(row) => row.n}
        emptyState={<p>vazio</p>}
      />,
    );

    expect(screen.getByRole('table', { name: 'Jobs da fila' })).toBeInTheDocument();
    expect(screen.getByRole('list', { name: 'Jobs da fila' })).toBeInTheDocument();
  });
});
