import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { describe, expect, it } from 'vitest';

import { biggestDropScene, RetentionChart } from './RetentionChart';
import type { RetentionDrop, RetentionMarker } from './RetentionChart';

// Exemplo da ficha: cenas em 0 s, 45 s e 150 s de um vídeo de 300 s; queda da cena 2 = 0,27.
const CURVE = [
  [0, 1],
  [0.15, 0.82],
  [0.5, 0.55],
  [1, 0.4],
];
const MARKERS: RetentionMarker[] = [
  { scene_id: 's1', index: 1, start_s: 0, start_ratio: 0, narration_text: 'Abertura' },
  { scene_id: 's2', index: 2, start_s: 45, start_ratio: 0.15, narration_text: 'Explicação' },
  { scene_id: 's3', index: 3, start_s: 150, start_ratio: 0.5, narration_text: 'Fechamento' },
];
const DROPS: RetentionDrop[] = [
  {
    scene_id: 's1',
    index: 1,
    start_ratio: 0,
    retention_at_start: 1,
    retention_at_end: 0.82,
    drop: 0.18,
  },
  {
    scene_id: 's2',
    index: 2,
    start_ratio: 0.15,
    retention_at_start: 0.82,
    retention_at_end: 0.55,
    drop: 0.27,
  },
  {
    scene_id: 's3',
    index: 3,
    start_ratio: 0.5,
    retention_at_start: 0.55,
    retention_at_end: 0.4,
    drop: 0.15,
  },
];

describe('biggestDropScene', () => {
  it('escolhe a cena de maior queda e devolve null sem quedas', () => {
    expect(biggestDropScene(DROPS)).toBe('s2');
    expect(biggestDropScene([])).toBeNull();
  });
});

describe('RetentionChart', () => {
  it('destaca a cena de maior queda', () => {
    render(<RetentionChart curve={CURVE} markers={MARKERS} drops={DROPS} />);

    const highlighted = screen.getByRole('button', { name: /Cena 2/ });
    expect(highlighted).toHaveAttribute('data-highlight', 'true');
    expect(highlighted).toHaveTextContent('Maior queda');
    expect(screen.getByRole('button', { name: /Cena 1/ })).not.toHaveAttribute('data-highlight');
  });

  it('a tabela alternativa tem uma linha por cena', () => {
    render(<RetentionChart curve={CURVE} markers={MARKERS} drops={DROPS} />);

    const table = screen.getByRole('table', { name: 'Retenção por cena' });
    const rows = within(table).getAllByRole('row');
    // Uma linha de cabeçalho e uma por cena.
    expect(rows).toHaveLength(DROPS.length + 1);
    expect(within(table).getByText('27,0')).toBeInTheDocument();
  });

  it('mostra a narração da cena ao clicar no marcador', async () => {
    render(<RetentionChart curve={CURVE} markers={MARKERS} drops={DROPS} />);

    await userEvent.click(screen.getByRole('button', { name: /Cena 2/ }));

    expect(screen.getByText('Explicação')).toBeInTheDocument();
  });

  it('não tem violações de acessibilidade', async () => {
    const { container } = render(<RetentionChart curve={CURVE} markers={MARKERS} drops={DROPS} />);

    expect(await axe(container)).toHaveNoViolations();
  });
});
