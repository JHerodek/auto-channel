import { render, screen, within } from '@testing-library/react';
import { axe } from 'jest-axe';
import { describe, expect, it } from 'vitest';

import { ByVideoTable } from './ByVideoTable';
import { MarginChart } from './MarginChart';
import { makeMoneyView } from './money';
import { RevenueChart } from './RevenueChart';

const month = (m: string, margin: string) => ({
  month: m,
  revenue_usd: '10.00',
  cost_usd: '4.00',
  margin_usd: margin,
});

describe('MarginChart', () => {
  it('com um único mês ainda mostra a tabela com a margem', () => {
    render(<MarginChart months={[month('2026-11', '6.00')]} />);
    expect(screen.getByRole('cell', { name: /\+US\$\s6,00/ })).toHaveTextContent('lucro');
  });

  it('sem meses mostra texto de vazio', () => {
    render(<MarginChart months={[]} />);
    expect(screen.getByText('Sem dados mensais no período.')).toBeInTheDocument();
  });

  it('margem negativa diz prejuízo; zero e -0.0000 dizem equilíbrio', () => {
    render(
      <MarginChart
        months={[month('2026-09', '-2.00'), month('2026-10', '0.00'), month('2026-11', '-0.0000')]}
      />,
    );
    const cells = screen
      .getAllByRole('cell')
      .filter((cell) => /lucro|prejuízo|equilíbrio/.test(cell.textContent));
    expect(cells[0]).toHaveTextContent('prejuízo');
    expect(cells[1]).toHaveTextContent('equilíbrio');
    expect(cells[2]).toHaveTextContent('equilíbrio');
    expect(cells[2]).not.toHaveTextContent('prejuízo');
  });
});

describe('ByVideoTable', () => {
  it('mostra 0 visualizações como 0 e RPM nulo como "sem dados" com a explicação', () => {
    render(
      <ByVideoTable
        rows={[{ publication_id: 'a', label: 'Vídeo A', revenue_usd: '0.00', views: 0, rpm: null }]}
      />,
    );
    expect(screen.getByRole('cell', { name: '0' })).toBeInTheDocument();
    expect(
      screen.getByRole('cell', { name: /sem dados.*sem visualizações para calcular/ }),
    ).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: /US\$\s0,00/ })).toBeInTheDocument();
  });

  it('RPM zero real aparece como US$ 0,00', () => {
    render(
      <ByVideoTable
        rows={[
          { publication_id: 'a', label: 'Vídeo A', revenue_usd: '0.00', views: 5, rpm: '0.00' },
        ]}
      />,
    );
    expect(screen.queryByText(/sem dados/)).not.toBeInTheDocument();
  });
});

describe('RevenueChart', () => {
  const days = [
    { day: '2026-11-05', total_usd: '3.00', values: { manual: '2.00', studio_csv: '1.00' } },
  ];

  it('a legenda mantém a cor por chave mesmo quando uma fonte some', () => {
    const { rerender } = render(
      <RevenueChart days={days} keys={['youtube_api', 'studio_csv', 'manual']} group="source" />,
    );
    const swatch = (label: string) =>
      within(screen.getByRole('list', { name: /Receita por dia/ })).getByText(label)
        .previousElementSibling as HTMLElement;
    const before = swatch('Lançamento manual').style.backgroundColor;
    expect(before).toBe('var(--chart-3)');
    rerender(<RevenueChart days={days} keys={['manual']} group="source" />);
    expect(swatch('Lançamento manual').style.backgroundColor).toBe(before);
  });

  it('a legenda distingue as séries também por padrão, não só por cor', () => {
    render(<RevenueChart days={days} keys={['studio_csv', 'manual']} group="source" />);
    const legend = within(screen.getByRole('list', { name: /Receita por dia/ }));
    const csv = legend.getByText('CSV do Studio').previousElementSibling as HTMLElement;
    const manual = legend.getByText('Lançamento manual').previousElementSibling as HTMLElement;
    expect(csv.style.backgroundImage).not.toBe('');
    expect(manual.style.backgroundImage).not.toBe(csv.style.backgroundImage);
  });

  it('não tem violações de acessibilidade', async () => {
    const { container } = render(
      <RevenueChart days={days} keys={['studio_csv', 'manual']} group="source" />,
    );
    expect(await axe(container)).toHaveNoViolations();
  });
});

describe('moeda de exibição nos gráficos e na tabela', () => {
  const brl = makeMoneyView('BRL', '5.2');

  it('MarginChart converte a tabela para BRL', () => {
    render(<MarginChart months={[month('2026-11', '6.00')]} money={brl} />);
    expect(screen.getByRole('cell', { name: /\+R\$\s31,20/ })).toHaveTextContent('lucro');
    expect(screen.getAllByRole('cell', { name: /R\$\s52,00/ })).toHaveLength(1);
  });

  it('RevenueChart converte a tabela sr-only', () => {
    render(
      <RevenueChart
        days={[{ day: '2026-11-05', total_usd: '10.00', values: { manual: '10.00' } }]}
        keys={['manual']}
        group="source"
        money={brl}
      />,
    );
    const table = screen.getByRole('table', { hidden: true });
    expect(within(table).getAllByText(/R\$\s52,00/).length).toBeGreaterThan(0);
  });

  it('ByVideoTable converte receita e RPM', () => {
    render(
      <ByVideoTable
        rows={[{ publication_id: 'a', label: 'V', revenue_usd: '10.00', views: 1000, rpm: '2.00' }]}
        money={brl}
      />,
    );
    expect(screen.getAllByText(/R\$\s52,00/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/R\$\s10,40/).length).toBeGreaterThan(0);
  });
});
