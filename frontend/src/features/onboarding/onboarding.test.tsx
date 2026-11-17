import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { RecordedCall } from '@/test/render';
import { fakeFetch, renderAt } from '@/test/render';

describe('onboarding', () => {
  let calls: RecordedCall[];

  beforeEach(() => {
    calls = [];
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('sem chave e sem projeto, qualquer rota leva ao passo 1', async () => {
    vi.stubGlobal('fetch', fakeFetch({ theme: 'light', completed: false }, [], [], calls));

    const { router } = renderAt('/queue');

    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/onboarding');
    });
    expect(
      await screen.findByRole('heading', { name: 'Chave da API do Gemini' }),
    ).toBeInTheDocument();
  });

  it('salva a chave, mostra só os últimos 4 caracteres e não deixa o segredo no DOM', async () => {
    vi.stubGlobal('fetch', fakeFetch({ theme: 'light', completed: false }, [], [], calls));
    renderAt('/onboarding');
    const user = userEvent.setup();

    const input = await waitFor(() => {
      const field = document.querySelector('input[type="password"]');
      if (!(field instanceof HTMLInputElement)) throw new Error('campo de chave não encontrado');
      return field;
    });
    await user.type(input, 'test-key-0000');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));

    expect(await screen.findByText('••••0000')).toBeInTheDocument();
    expect(document.querySelector('input[type="password"]')).toBeNull();
    expect(document.body.textContent).not.toContain('test-key-0000');
    expect(calls[0]?.body).toMatchObject({ provider: 'gemini', kind: 'api_key' });
  });

  it('o passo de voz envia o provedor escolhido', async () => {
    vi.stubGlobal('fetch', fakeFetch({ theme: 'light', completed: false }, [], [], calls));
    renderAt('/onboarding');
    const user = userEvent.setup();
    const field = await waitFor(() => {
      const el = document.querySelector('input[type="password"]');
      if (!(el instanceof HTMLInputElement)) throw new Error('sem campo');
      return el;
    });
    await user.type(field, 'test-key-0000');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));
    await user.click(await screen.findByRole('button', { name: 'Continuar' }));

    await user.click(await screen.findByRole('radio', { name: 'Piper (local)' }));
    await user.click(screen.getByRole('button', { name: 'Continuar' }));

    await waitFor(() => {
      expect(calls.find((call) => call.path === '/api/v1/settings/voice')?.body).toEqual({
        provider: 'piper',
      });
    });
  });

  it('erro do servidor mostra o título, e o primeiro projeto leva à esteira', async () => {
    vi.stubGlobal('fetch', fakeFetch({ theme: 'light', completed: false }, [], [], calls));
    const { router } = renderAt('/onboarding');
    const user = userEvent.setup();
    const field = await waitFor(() => {
      const el = document.querySelector('input[type="password"]');
      if (!(el instanceof HTMLInputElement)) throw new Error('sem campo');
      return el;
    });
    await user.type(field, 'test-key-0000');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));
    await user.click(await screen.findByRole('button', { name: 'Continuar' }));
    await user.click(await screen.findByRole('button', { name: 'Continuar' }));

    const nome = await screen.findByLabelText('Nome do canal');
    await user.type(nome, 'Erro');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Slug já existe');

    await user.clear(nome);
    await user.type(nome, 'Canal Novo');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));

    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/p/novo-canal/pipeline');
    });
  });

  it('o passo atual é marcado com aria-current', async () => {
    vi.stubGlobal('fetch', fakeFetch({ theme: 'light', completed: false }, [], [], calls));
    renderAt('/onboarding');

    const steps = await screen.findByRole('list', { name: 'Passos do assistente' });
    expect(within(steps).getAllByRole('listitem')[0]).toHaveAttribute('aria-current', 'step');
  });
});
