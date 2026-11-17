import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { axe } from 'jest-axe';

import { SecretField } from '@/components/SecretField';

describe('SecretField', () => {
  it('mostra só os últimos 4 caracteres quando já há segredo', () => {
    render(<SecretField label="Chave Gemini" last4="0000" onReplace={vi.fn()} />);

    expect(screen.getByText('••••0000')).toBeInTheDocument();
    expect(screen.queryByDisplayValue(/./)).toBeNull();
  });

  it('salva, limpa o campo e não deixa o valor no DOM', async () => {
    const onReplace = vi.fn().mockResolvedValue(undefined);
    render(<SecretField label="Chave Gemini" onReplace={onReplace} />);

    const input = screen.getByLabelText('Chave Gemini');
    fireEvent.change(input, { target: { value: 'segredo-de-teste' } });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => {
      expect(onReplace).toHaveBeenCalledWith('segredo-de-teste');
    });
    await waitFor(() => {
      expect(screen.queryByText('segredo-de-teste')).toBeNull();
    });
    expect(document.body.innerHTML).not.toContain('segredo-de-teste');
  });

  it('não tem violações de acessibilidade', async () => {
    const { container } = render(
      <SecretField label="Chave Gemini" last4="0000" onReplace={vi.fn()} onTest={vi.fn()} />,
    );
    expect(await axe(container)).toHaveNoViolations();
  });
});
