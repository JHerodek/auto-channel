import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { SaveStatus } from './SaveStatus';

describe('SaveStatus', () => {
  it('shows the saved version', () => {
    render(<SaveStatus version={5} saving={false} error={null} />);
    expect(screen.getByRole('status')).toHaveTextContent('Salvo · versão 5');
  });

  it('shows saving, and the error reason in an alert outside the status', () => {
    const { rerender } = render(<SaveStatus version={5} saving error={null} />);
    expect(screen.getByRole('status')).toHaveTextContent('Salvando…');
    rerender(<SaveStatus version={5} saving error="o clipe zeraria" />);
    expect(screen.getByRole('alert')).toHaveTextContent('o clipe zeraria');
    expect(screen.getByRole('status')).not.toHaveTextContent('o clipe zeraria');
  });

  it('lists the saved versions and marks the current one', () => {
    render(
      <SaveStatus
        version={2}
        saving={false}
        error={null}
        versions={[
          { version: 2, is_current: true, created_at: '2026-01-02T10:00:00Z' },
          { version: 1, is_current: false, created_at: '2026-01-01T10:00:00Z' },
        ]}
      />,
    );
    const items = screen.getByTestId('version-list').querySelectorAll('li');
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent('versão 2');
    expect(items[0]).toHaveTextContent('atual');
    expect(items[1]).not.toHaveTextContent('atual');
  });

  it('tells that autosave froze the latest version', () => {
    render(
      <SaveStatus
        version={2}
        saving={false}
        error={null}
        versions={[
          { version: 2, is_current: true, created_at: '2026-01-02T10:00:00Z' },
          { version: 1, is_current: false, created_at: '2026-01-01T10:00:00Z' },
        ]}
      />,
    );
    expect(screen.getByRole('status')).toHaveTextContent(/versão congelada em 02\/01\/2026/);
    const details = screen.getByText(/Versões \(2\)/).closest('details');
    expect(
      within(details as HTMLElement).getByText(/a cada 10 edições ou 30 s/),
    ).toBeInTheDocument();
  });

  it('has no alert when there is no error', () => {
    render(<SaveStatus version={1} saving={false} error={null} />);
    expect(screen.queryByRole('alert')).toBeNull();
  });
});
