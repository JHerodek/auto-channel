import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render as rtlRender, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { MemoryRouter } from 'react-router-dom';

import AboutPage from './AboutPage';

function render(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return rtlRender(
    <MemoryRouter>
      <QueryClientProvider client={client}>{ui}</QueryClientProvider>
    </MemoryRouter>,
  );
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

const STEPS = [
  { step: 'integridade', status: 'ok', message: 'banco íntegro' },
  { step: 'FFmpeg', status: 'attention', message: 'FFmpeg ausente ou não executa' },
];

function fakeBackend() {
  return (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const raw = input instanceof Request ? input.url : String(input);
    const url = new URL(raw, 'http://localhost');
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    if (url.pathname === '/api/v1/system/version')
      return Promise.resolve(json({ version: '0.1.0' }));
    if (url.pathname === '/api/v1/system/diagnostics' && method === 'POST') {
      return Promise.resolve(json({ job_id: 'j1' }, 202));
    }
    if (url.pathname === '/api/v1/system/diagnostics')
      return Promise.resolve(json({ steps: STEPS }));
    if (url.pathname === '/api/v1/system/diagnostic-bundle') {
      return Promise.resolve(
        json({ name: 'diagnostico-20261123-100000.zip', size_bytes: 10 }, 201),
      );
    }
    return Promise.resolve(json({ detail: 'não previsto' }, 404));
  };
}

type Bridge = Record<string, unknown>;

describe('AboutPage', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', fakeBackend());
    delete (window as unknown as { autochannel?: Bridge }).autochannel;
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    delete (window as unknown as { autochannel?: Bridge }).autochannel;
  });

  it('mostra versão, autor e licença, e abre a licença pela ponte do desktop', async () => {
    const legalText = vi.fn(() => Promise.resolve('Apache License 2.0'));
    (window as unknown as { autochannel: Bridge }).autochannel = { legalText };
    render(<AboutPage />);

    expect(await screen.findByText(/Versão: 0\.1\.0/)).toBeInTheDocument();
    expect(screen.getByText(/Autor: jherodek/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Ver a licença' }));
    expect(await screen.findByText('Apache License 2.0')).toBeInTheDocument();
    expect(legalText).toHaveBeenCalledWith('LICENSE');
  });

  it('fora do desktop não mostra os botões de licença, só a explicação', () => {
    render(<AboutPage />);

    expect(screen.queryByRole('button', { name: 'Ver a licença' })).not.toBeInTheDocument();
    expect(
      screen.getByText('Os textos legais aparecem no aplicativo instalado.'),
    ).toBeInTheDocument();
  });

  it('reparo cancelado diz que nada foi alterado', async () => {
    (window as unknown as { autochannel: Bridge }).autochannel = {
      repair: () => Promise.resolve({ status: 'cancelled' as const }),
    };
    render(<AboutPage />);

    await userEvent.click(screen.getByRole('button', { name: 'Reparar' }));

    expect(await screen.findByText('Reparo cancelado. Nada foi alterado.')).toBeInTheDocument();
  });

  it('fora do desktop não mostra o botão Reparar e explica onde ele fica', () => {
    render(<AboutPage />);

    expect(screen.queryByRole('button', { name: 'Reparar' })).not.toBeInTheDocument();
    expect(screen.getByText('O reparo está disponível no aplicativo.')).toBeInTheDocument();
  });

  it('mostra o diagnóstico com ícone e texto, incluindo o item de atenção', async () => {
    render(<AboutPage />);

    await userEvent.click(screen.getByRole('button', { name: 'Executar diagnóstico' }));

    expect(await screen.findByText('FFmpeg:')).toBeInTheDocument();
    expect(screen.getByText('FFmpeg ausente ou não executa')).toBeInTheDocument();
    expect(screen.getByText('banco íntegro')).toBeInTheDocument();
  });

  it('gera o pacote e mostra o nome do arquivo, sem caminho do usuário', async () => {
    render(<AboutPage />);

    await userEvent.click(screen.getByRole('button', { name: 'Gerar pacote de diagnóstico' }));

    expect(await screen.findByRole('status')).toHaveTextContent('diagnostico-20261123-100000.zip');
  });

  it('reparo com código 2 mostra o alerta e abre o log pela ponte', async () => {
    const openLogs = vi.fn(() => Promise.resolve());
    const repair = vi.fn(() =>
      Promise.resolve({ status: 'done' as const, exitCode: 2, logPath: '/x/repair.log' }),
    );
    (window as unknown as { autochannel: Bridge }).autochannel = { repair, openLogs };
    render(<AboutPage />);

    await userEvent.click(screen.getByRole('button', { name: 'Reparar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('precisa da sua atenção');
    await userEvent.click(screen.getByRole('button', { name: 'Abrir o log' }));

    await waitFor(() => {
      expect(openLogs).toHaveBeenCalledTimes(1);
    });
    expect(screen.getByRole('link', { name: 'Restaurar backup' })).toHaveAttribute(
      'href',
      '/settings/backup',
    );
  });

  it('não tem violações de acessibilidade', async () => {
    const { container } = render(<AboutPage />);

    expect(await axe(container)).toHaveNoViolations();
  });
});
