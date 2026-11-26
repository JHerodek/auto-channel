import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { UploadClip } from './UploadClip';

/** XMLHttpRequest falso: responde com o status e o corpo combinados. */
function stubXhr(status: number, body: unknown) {
  const sent: FormData[] = [];
  class FakeXhr {
    status = 0;
    responseText = '';
    withCredentials = false;
    upload: { onprogress: ((event: ProgressEvent) => void) | null } = { onprogress: null };
    onload: (() => void) | null = null;
    onerror: (() => void) | null = null;
    open = vi.fn();
    send(form: FormData) {
      sent.push(form);
      this.status = status;
      this.responseText = JSON.stringify(body);
      this.onload?.();
    }
  }
  vi.stubGlobal('XMLHttpRequest', FakeXhr);
  return sent;
}

function renderUpload() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <UploadClip projectId="p1" productionId="pr1" sceneId="s1" />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('UploadClip', () => {
  it('sends the chosen file and confirms', async () => {
    const sent = stubXhr(201, { id: 's1' });
    const { container } = renderUpload();
    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    await userEvent.upload(input, new File(['x'], 'clip.mp4', { type: 'video/mp4' }));

    expect(await screen.findByText(/clipe próprio aplicado/i)).toBeInTheDocument();
    expect((sent[0]?.get('file') as File).name).toBe('clip.mp4');
  });

  it('shows the problem title when the server answers 422', async () => {
    stubXhr(422, { code: 'scene.invalid_media', title: 'Arquivo de mídia inválido', status: 422 });
    const { container } = renderUpload();
    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    await userEvent.upload(input, new File(['x'], 'clip.mp4', { type: 'video/mp4' }), {
      applyAccept: false,
    });

    expect(await screen.findByRole('alert')).toHaveTextContent('Arquivo de mídia inválido');
  });
});
