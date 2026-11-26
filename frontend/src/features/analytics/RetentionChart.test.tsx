import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';

import { RetentionChart } from './RetentionChart';
import type { RetentionDrop, RetentionMarker } from './RetentionChart';

const CURVE = Array.from({ length: 100 }, (_, i) => (i === 14 ? 0.82 : i === 49 ? 0.55 : 0.9));
const MARKERS: RetentionMarker[] = [
  { scene_id: 's1', index: 1, start_ratio: 0, narration: 'Abertura do vídeo' },
  { scene_id: 's2', index: 2, start_ratio: 0.15, narration: 'Explicação do problema' },
  { scene_id: 's3', index: 3, start_ratio: 0.5, narration: 'Fechamento' },
];
const DROPS: RetentionDrop[] = [
  {
    scene_id: 's1',
    index: 1,
    start_ratio: 0,
    end_ratio: 0.15,
    retention_at_start: 1,
    retention_at_end: 0.82,
    drop: 0.18,
  },
  {
    scene_id: 's2',
    index: 2,
    start_ratio: 0.15,
    end_ratio: 0.5,
    retention_at_start: 0.82,
    retention_at_end: 0.55,
    drop: 0.27,
  },
  {
    scene_id: 's3',
    index: 3,
    start_ratio: 0.5,
    end_ratio: 1,
    retention_at_start: 0.55,
    retention_at_end: 0.4,
    drop: 0.15,
  },
];

describe('RetentionChart', () => {
  it('marca a cena com maior queda e lista uma linha por cena na tabela alternativa', () => {
    render(<RetentionChart curve={CURVE} markers={MARKERS} drops={DROPS} />);
    expect(
      screen.getByRole('button', { name: /Cena 2: queda de 27%.*maior queda/ }),
    ).toBeInTheDocument();
    const table = screen.getByRole('table');
    expect(within(table).getAllByRole('row')).toHaveLength(DROPS.length + 1);
  });

  it('esconde o gráfico do leitor de tela; a tabela sr-only é a alternativa', () => {
    const { container } = render(<RetentionChart curve={CURVE} markers={MARKERS} drops={DROPS} />);
    const hidden = container.querySelector('figure > div[aria-hidden="true"]');
    expect(hidden).not.toBeNull();
    expect(
      screen.getByRole('table', { name: 'Retenção no início e no fim de cada cena' }),
    ).toBeInTheDocument();
  });

  it('ao escolher uma cena mostra a narração dela', async () => {
    render(<RetentionChart curve={CURVE} markers={MARKERS} drops={DROPS} />);
    await userEvent.click(screen.getByRole('button', { name: /Cena 2/ }));
    expect(screen.getByText('Explicação do problema')).toBeInTheDocument();
  });
});
