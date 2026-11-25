import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ImportCsvDialog, MAX_CSV_BYTES } from '@/features/revenue/ImportCsvDialog';
import { uploadFile } from '@/features/production/scenes/UploadClip';
import { ProblemError } from '@/lib/problem';

vi.mock('@/features/production/scenes/UploadClip', () => ({ uploadFile: vi.fn() }));
const upload = vi.mocked(uploadFile);

const PREVIEW = {
  rows: 10,
  inserted: 7,
  updated: 2,
  unchanged: 1,
  ignored_columns: ['Foo'],
  warnings: ['Vídeo sem correspondência: X'],
};

function setup() {
  const onImported = vi.fn();
  const onCancel = vi.fn();
  render(<ImportCsvDialog projectId="p1" onImported={onImported} onCancel={onCancel} />);
  return { onImported, onCancel };
}

function csv(name = 'receita.csv', content = 'Data,Receita\n2026-12-07,1.2\n') {
  return new File([content], name, { type: 'text/csv' });
}

describe('ImportCsvDialog', () => {
  beforeEach(() => {
    upload.mockReset();
  });

  it('shows the dry-run preview before writing anything', async () => {
    upload.mockResolvedValueOnce(PREVIEW);
    setup();
    await userEvent.upload(screen.getByLabelText(/Arquivo CSV/), csv());

    expect(await screen.findByText(/10 linhas lidas: 7 novas, 2 atualizadas/)).toBeInTheDocument();
    expect(screen.getByText(/Foo/)).toBeInTheDocument();
    expect(screen.getByText(/Vídeo sem correspondência/)).toBeInTheDocument();
    expect(upload).toHaveBeenCalledTimes(1);
    expect(upload.mock.calls[0]?.[0]).toBe('/api/v1/projects/p1/revenue/imports?dry_run=true');
  });

  it('confirms the import and notifies the parent', async () => {
    upload.mockResolvedValueOnce(PREVIEW).mockResolvedValueOnce(PREVIEW);
    const { onImported } = setup();
    await userEvent.upload(screen.getByLabelText(/Arquivo CSV/), csv());
    await userEvent.click(await screen.findByRole('button', { name: 'Confirmar importação' }));

    await waitFor(() => {
      expect(onImported).toHaveBeenCalled();
    });
    expect(upload.mock.calls[1]?.[0]).toBe('/api/v1/projects/p1/revenue/imports');
  });

  it('shows the server problem and keeps confirm disabled', async () => {
    upload.mockRejectedValueOnce(
      new ProblemError({ title: 'CSV inválido', detail: 'a coluna de data não foi encontrada' }),
    );
    setup();
    await userEvent.upload(screen.getByLabelText(/Arquivo CSV/), csv());

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'CSV inválido: a coluna de data não foi encontrada',
    );
    expect(screen.getByRole('button', { name: 'Confirmar importação' })).toBeDisabled();
  });

  it('refuses files that are not .csv or are too large without calling the server', async () => {
    setup();
    const input = screen.getByLabelText(/Arquivo CSV/);
    await userEvent.upload(input, new File(['x'], 'receita.txt'), { applyAccept: false });
    expect(await screen.findByRole('alert')).toHaveTextContent('Escolha um arquivo .csv.');

    const big = csv('grande.csv');
    Object.defineProperty(big, 'size', { value: MAX_CSV_BYTES + 1 });
    await userEvent.upload(input, big);
    expect(await screen.findByRole('alert')).toHaveTextContent('passa de 5 MB');
    expect(upload).not.toHaveBeenCalled();
  });

  it('disables confirm when everything was already imported', async () => {
    upload.mockResolvedValueOnce({ ...PREVIEW, inserted: 0, updated: 0, unchanged: 10 });
    setup();
    await userEvent.upload(screen.getByLabelText(/Arquivo CSV/), csv());

    expect(await screen.findByText(/Nada para gravar/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Confirmar importação' })).toBeDisabled();
  });
});
