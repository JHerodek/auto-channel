import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { describe, expect, it, vi } from 'vitest';

import { SecretField } from '@/components/SecretField';

describe('SecretField', () => {
  it('sem segredo mostra "Não configurado" e o campo', () => {
    render(<SecretField label="Gemini" onReplace={() => Promise.resolve()} />);

    expect(screen.getByText('Não configurado')).toBeInTheDocument();
    expect(document.querySelector('input[type="password"]')).not.toBeNull();
  });

  it('com segredo mostra só os últimos 4 caracteres', () => {
    render(<SecretField label="Gemini" last4="0000" onReplace={() => Promise.resolve()} />);

    expect(screen.getByText('••••0000')).toBeInTheDocument();
  });

  it('depois de salvar, o valor digitado não fica no DOM', async () => {
    const onReplace = vi.fn(() => Promise.resolve());
    render(<SecretField label="Gemini" onReplace={onReplace} />);
    const user = userEvent.setup();

    await user.type(document.querySelector('input') as HTMLInputElement, 'test-key-9999');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => {
      expect(onReplace).toHaveBeenCalledWith('test-key-9999');
    });
    expect(document.body.textContent).not.toContain('test-key-9999');
    expect(document.querySelector('input')).toBeNull();
  });

  it('não tem violações de acessibilidade', async () => {
    const { container } = render(
      <SecretField label="Gemini" last4="0000" onReplace={() => Promise.resolve()} />,
    );

    expect(await axe(container)).toHaveNoViolations();
  });
});
