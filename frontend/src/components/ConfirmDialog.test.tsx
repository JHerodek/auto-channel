import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { ConfirmDialog } from '@/components/ConfirmDialog';

function setup(requireText?: string) {
  const onConfirm = vi.fn();
  const onCancel = vi.fn();
  render(
    <ConfirmDialog
      open
      title="Excluir projeto"
      description="Esta ação não pode ser desfeita."
      confirmLabel="Excluir"
      requireText={requireText}
      danger
      onConfirm={onConfirm}
      onCancel={onCancel}
    />,
  );
  return { onConfirm, onCancel };
}

describe('ConfirmDialog', () => {
  it('fecha com Esc e com o botão Cancelar', () => {
    const { onCancel } = setup();
    fireEvent.keyDown(document, { key: 'Escape' });
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(onCancel).toHaveBeenCalledTimes(2);
  });

  it('exige digitar o nome do recurso quando requireText é informado', () => {
    const { onConfirm } = setup('canal-x');
    const confirm = screen.getByRole('button', { name: 'Excluir' });
    expect(confirm).toBeDisabled();

    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'canal-x' } });
    expect(confirm).toBeEnabled();

    fireEvent.click(confirm);
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it('não renderiza nada quando fechado', () => {
    render(
      <ConfirmDialog
        open={false}
        title="x"
        description="y"
        confirmLabel="z"
        onConfirm={vi.fn()}
        onCancel={vi.fn()}
      />,
    );
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});
