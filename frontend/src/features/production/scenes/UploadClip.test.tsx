import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { UploadClip } from './UploadClip';

/** XMLHttpRequest falso: responde com o status e o corpo configurados. */
class FakeXHR {
  static status = 201;
  static body = '{}';
  status = 0;
  responseText = '';
  withCredentials = false;
  upload = { onprogress: null as null | ((e: ProgressEvent) => void) };
  onload: null | (() => void) = null;
  onerror: null | (() => void) = null;
  open() {}
  send() {
    this.status = FakeXHR.status;
    this.responseText = FakeXHR.body;
    this.onload?.();
  }
}

function renderClip() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <UploadClip projectId="p1" productionId="pr1" sceneId="s1" />
    </QueryClientProvider>,
  );
}

function pickFile(file: File) {
  const input = document.querySelector('input[type="file"]') as HTMLInputElement;
  return userEvent.upload(input, file);
}

describe('UploadClip', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('mostra o título do problema quando o servidor recusa o arquivo (422)', async () => {
    vi.stubGlobal('XMLHttpRequest', FakeXHR);
    FakeXHR.status = 422;
    FakeXHR.body = JSON.stringify({ title: 'Mídia inválida', code: 'scene.invalid_media' });
    renderClip();
    await pickFile(new File(['not a video'], 'falso.mp4', { type: 'video/mp4' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Mídia inválida');
  });

  it('confirma o envio quando o servidor aceita o clipe (201)', async () => {
    vi.stubGlobal('XMLHttpRequest', FakeXHR);
    FakeXHR.status = 201;
    FakeXHR.body = '{}';
    renderClip();
    await pickFile(new File(['mp4'], 'corte.mp4', { type: 'video/mp4' }));
    expect(
      await screen.findByText('Clipe próprio aplicado. A cena será re-renderizada.'),
    ).toBeInTheDocument();
  });

  it('recusa arquivo acima de 500 MB sem chamar o servidor', async () => {
    const xhr = vi.fn();
    vi.stubGlobal('XMLHttpRequest', xhr);
    renderClip();
    const big = new File(['x'], 'grande.mp4', { type: 'video/mp4' });
    Object.defineProperty(big, 'size', { value: 501 * 1024 * 1024 });
    await pickFile(big);
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Arquivo grande demais: o limite é de 500 MB.',
    );
    expect(xhr).not.toHaveBeenCalled();
  });
});
