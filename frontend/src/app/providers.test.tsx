import { render, waitFor } from '@testing-library/react';
import { useQuery } from '@tanstack/react-query';
import { describe, expect, it, vi } from 'vitest';

import { Providers, TOKEN_REQUIRED_EVENT } from '@/app/providers';

function Failing() {
  useQuery({
    queryKey: ['sem-token'],
    queryFn: () =>
      Promise.reject(Object.assign(new Error('x'), { code: 'security.missing_token' })),
  });
  return null;
}

describe('Providers', () => {
  it('avisa quando uma consulta falha por token ausente', async () => {
    const listener = vi.fn();
    window.addEventListener(TOKEN_REQUIRED_EVENT, listener);

    render(
      <Providers>
        <Failing />
      </Providers>,
    );

    await waitFor(() => {
      expect(listener).toHaveBeenCalled();
    });
    window.removeEventListener(TOKEN_REQUIRED_EVENT, listener);
  });

  it('avisa também quando o cookie de sessão foi recusado (token inválido)', async () => {
    const listener = vi.fn();
    window.addEventListener(TOKEN_REQUIRED_EVENT, listener);

    render(
      <Providers>
        <FailingInvalid />
      </Providers>,
    );

    await waitFor(() => {
      expect(listener).toHaveBeenCalled();
    });
    window.removeEventListener(TOKEN_REQUIRED_EVENT, listener);
  });
});

function FailingInvalid() {
  useQuery({
    queryKey: ['token-invalido'],
    queryFn: () =>
      Promise.reject(Object.assign(new Error('x'), { code: 'security.invalid_token' })),
  });
  return null;
}
