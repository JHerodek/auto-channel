import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { axe } from 'jest-axe';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AgentModeSection, type AgentConfigureInput, type AgentStatus } from './AgentModeSection';

const TOKEN = 'acag_' + 't'.repeat(43); // inventado
const KEY = 'a'.repeat(44); // formato de teste, inventado

const STOPPED: AgentStatus = {
  enabled: false,
  url: '',
  state: 'stopped',
  detail: '',
  hasSecrets: false,
};

function installBridge(
  status: AgentStatus,
  configure?: (input: AgentConfigureInput) => Promise<AgentStatus>,
) {
  const bridge = {
    agentStatus: vi.fn(() => Promise.resolve(status)),
    agentConfigure: vi.fn(configure ?? (() => Promise.resolve(status))),
  };
  (window as unknown as { autochannel?: unknown }).autochannel = bridge;
  return bridge;
}

afterEach(() => {
  delete (window as unknown as { autochannel?: unknown }).autochannel;
});

describe('Modo agente (F6-T05)', () => {
  it('não aparece fora do app desktop', () => {
    render(<AgentModeSection />);
    expect(screen.queryByRole('heading', { name: 'Modo agente' })).not.toBeInTheDocument();
  });

  it('mostra o estado atual sem nenhum segredo', async () => {
    installBridge({
      ...STOPPED,
      enabled: true,
      url: 'https://painel.exemplo.com',
      hasSecrets: true,
      state: 'running',
    });
    render(<AgentModeSection />);
    expect(await screen.findByText('Agente ativo')).toBeInTheDocument();
    expect(screen.getByRole('checkbox', { name: 'Ligar o modo agente' })).toBeChecked();
    expect(screen.getByLabelText('Endereço do painel')).toHaveValue('https://painel.exemplo.com');
    expect(
      screen.getByText('Token e chave guardados cifrados neste computador.'),
    ).toBeInTheDocument();
  });

  it('envia token e chave só ao salvar e apaga os campos depois', async () => {
    const bridge = installBridge(STOPPED);
    render(<AgentModeSection />);
    fireEvent.click(screen.getByRole('checkbox', { name: 'Ligar o modo agente' }));
    fireEvent.change(screen.getByLabelText('Endereço do painel'), {
      target: { value: 'https://painel.exemplo.com' },
    });
    fireEvent.change(screen.getByLabelText('Token do agente'), { target: { value: TOKEN } });
    fireEvent.change(screen.getByLabelText('Chave de assinatura'), { target: { value: KEY } });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));

    expect(await screen.findByText('Modo agente salvo.')).toBeInTheDocument();
    expect(bridge.agentConfigure).toHaveBeenCalledWith({
      enabled: true,
      url: 'https://painel.exemplo.com',
      token: TOKEN,
      signingKey: KEY,
    });
    expect(screen.getByLabelText('Token do agente')).toHaveValue('');
    expect(screen.getByLabelText('Chave de assinatura')).toHaveValue('');
    expect(document.body.textContent).not.toContain(TOKEN);
  });

  it('sem novo segredo, não manda token nem chave', async () => {
    const bridge = installBridge({
      ...STOPPED,
      url: 'https://painel.exemplo.com',
      hasSecrets: true,
    });
    render(<AgentModeSection />);
    await screen.findByText('Agente parado');
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    await waitFor(() => {
      expect(bridge.agentConfigure).toHaveBeenCalledTimes(1);
    });
    expect(bridge.agentConfigure.mock.calls[0]?.[0]).toEqual({
      enabled: false,
      url: 'https://painel.exemplo.com',
    });
  });

  it('mostra o motivo quando o processo principal recusa (URL sem HTTPS)', async () => {
    installBridge(STOPPED, () =>
      Promise.reject(
        new Error('A URL do painel precisa ser HTTPS (ex.: https://painel.exemplo.com).'),
      ),
    );
    render(<AgentModeSection />);
    fireEvent.change(screen.getByLabelText('Endereço do painel'), {
      target: { value: 'http://painel.exemplo.com' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('precisa ser HTTPS');
  });

  it('não tem violações de acessibilidade', async () => {
    installBridge(STOPPED);
    const { container } = render(<AgentModeSection />);
    await screen.findByText('Agente parado');
    expect(await axe(container)).toHaveNoViolations();
  });
});
