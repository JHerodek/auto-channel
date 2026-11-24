import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';

import { AlertsPanel, type Alert } from './AlertsPanel';

function renderPanel(alerts: Alert[]) {
  return render(
    <MemoryRouter>
      <AlertsPanel alerts={alerts} />
    </MemoryRouter>,
  );
}

describe('AlertsPanel', () => {
  it('says so when there are no alerts', () => {
    renderPanel([]);

    expect(screen.getByText('Nenhum alerta. Tudo em ordem.')).toBeInTheDocument();
  });

  it('shows the budget alert with a link to adjust the budget', () => {
    renderPanel([
      {
        kind: 'budget_alert',
        project_id: 'p1',
        project_name: 'Canal do sono',
        project_slug: 'canal-sono',
        pct: 85,
        platform: null,
        count: null,
      },
    ]);

    expect(
      screen.getByText('Canal do sono: Gasto do mês atingiu o alerta do orçamento: 85%'),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Ajustar orçamento' })).toHaveAttribute(
      'href',
      '/p/canal-sono/settings/ai',
    );
  });

  it('offers "Reconectar YouTube" for a revoked account', () => {
    renderPanel([
      {
        kind: 'token_revoked',
        project_id: 'p1',
        project_name: 'Canal do sono',
        project_slug: 'canal-sono',
        platform: 'youtube',
        pct: null,
        count: null,
      },
    ]);

    expect(screen.getByRole('link', { name: 'Reconectar YouTube' })).toHaveAttribute(
      'href',
      '/p/canal-sono/settings/accounts',
    );
  });

  it('offers "Liberar espaço" when the disk alert is raised', () => {
    renderPanel([
      {
        kind: 'disk_alert',
        pct: 91,
        project_id: null,
        project_name: null,
        project_slug: null,
        platform: null,
        count: null,
      },
    ]);

    expect(screen.getByText('Disco em 91%')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Liberar espaço' })).toHaveAttribute(
      'href',
      '/settings/storage',
    );
  });
});
