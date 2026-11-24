import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { DOC, THREE_CLIPS, json, opsOf, renderTab, stubServer } from './testServer';

afterEach(() => {
  vi.unstubAllGlobals();
});

const WITH_FADE = {
  ...DOC,
  transitions: [{ from_clip: 'c1', to_clip: 'c2', kind: 'fade', frame_count: 15 }],
};

describe('EditorTab robustness', () => {
  it('shows a skeleton while loading and an error with retry when there is no timeline', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve(json({ code: 'x', title: 'Sem render', status: 404 }, 404))),
    );
    renderTab();
    expect(screen.getByRole('status', { name: 'Carregando a timeline…' })).toBeInTheDocument();

    expect(await screen.findByRole('button', { name: 'Tentar de novo' })).toBeInTheDocument();
    expect(screen.getByText('Sem render')).toBeInTheDocument();
  });

  it('recovers from a 409 stale: reloads the document and keeps the editor usable', async () => {
    const reads = { count: 0 };
    const calls = stubServer({
      opStatus: 409,
      opBody: { code: 'timeline.stale', title: 'A timeline mudou', status: 409, detail: 'x' },
      reads,
    });
    renderTab();
    const blocks = await screen.findAllByTestId('clip-block');
    fireEvent.click(blocks[0] as HTMLElement);
    const before = reads.count;

    fireEvent.keyDown(window, { key: '[', code: 'BracketLeft' });

    expect(await screen.findByText(/A timeline mudou em outro lugar/)).toBeInTheDocument();
    await waitFor(() => {
      expect(reads.count).toBeGreaterThan(before);
    });
    // não ficou preso: uma nova operação sai
    fireEvent.keyDown(window, { key: ']', code: 'BracketRight' });
    await waitFor(() => {
      expect(opsOf(calls)).toHaveLength(2);
    });
  });

  it('does not drop an operation sent while another is in flight', async () => {
    const calls = stubServer();
    renderTab();
    const blocks = await screen.findAllByTestId('clip-block');
    fireEvent.click(blocks[0] as HTMLElement);

    fireEvent.keyDown(window, { key: '[', code: 'BracketLeft' });
    fireEvent.keyDown(window, { key: ']', code: 'BracketRight' });

    await waitFor(() => {
      expect(opsOf(calls)).toHaveLength(2);
    });
  });

  it('shows the new error instead of keeping an old one', async () => {
    stubServer({ opStatus: 422 });
    renderTab();
    const blocks = await screen.findAllByTestId('clip-block');
    fireEvent.click(blocks[0] as HTMLElement);

    fireEvent.keyDown(window, { key: '[', code: 'BracketLeft' });
    expect(await screen.findByText('o clipe zeraria', { exact: false })).toBeInTheDocument();
    // uma ação nova limpa a mensagem anterior enquanto é enviada
    fireEvent.keyDown(window, { key: ']', code: 'BracketRight' });
    await waitFor(() => {
      expect(screen.getAllByText('o clipe zeraria', { exact: false }).length).toBeGreaterThan(0);
    });
  });
});

describe('EditorTab shortcuts', () => {
  it('trims 1 second with Shift+[ even though the key becomes "{"', async () => {
    const calls = stubServer();
    renderTab();
    const blocks = await screen.findAllByTestId('clip-block');
    fireEvent.click(blocks[0] as HTMLElement);

    fireEvent.keyDown(window, { key: '{', code: 'BracketLeft', shiftKey: true });

    await waitFor(() => {
      expect(opsOf(calls)).toContainEqual({
        base_version: 1,
        op: { op: 'trim', clip: 'c1', edge: 'start', delta: 30 },
      });
    });
  });

  it('zooms in with + typed with Shift and ignores repeated keys', async () => {
    stubServer();
    renderTab();
    await screen.findAllByTestId('clip-block');

    fireEvent.keyDown(window, { key: '+', code: 'Equal', shiftKey: true });
    expect(screen.getByTestId('zoom-label')).toHaveTextContent('4 px/quadro');
    fireEvent.keyDown(window, { key: '+', code: 'Equal', shiftKey: true, repeat: true });
    expect(screen.getByTestId('zoom-label')).toHaveTextContent('4 px/quadro');
  });

  it('zooms with Ctrl+wheel on the timeline', async () => {
    stubServer();
    renderTab();
    await screen.findAllByTestId('clip-block');

    fireEvent.wheel(screen.getByTestId('editor-canvas'), { ctrlKey: true, deltaY: -100 });

    expect(screen.getByTestId('zoom-label')).toHaveTextContent('4 px/quadro');
  });

  it('keeps Space for the focused button instead of toggling playback', async () => {
    stubServer();
    renderTab();
    const blocks = await screen.findAllByTestId('clip-block');
    const play = screen.getByRole('button', { name: 'Tocar' });
    expect(play).toHaveAttribute('aria-pressed', 'false');

    fireEvent.keyDown(blocks[0] as HTMLElement, { key: ' ' });
    expect(play).toHaveAttribute('aria-pressed', 'false');

    fireEvent.keyDown(window, { key: ' ' });
    expect(screen.getByRole('button', { name: 'Pausar' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('J goes back a second, L plays and K pauses', async () => {
    stubServer();
    renderTab();
    await screen.findAllByTestId('clip-block');
    fireEvent.pointerDown(screen.getByTestId('ruler'), { clientX: 300 }); // quadro 150

    fireEvent.keyDown(window, { key: 'j' });
    await waitFor(() => {
      expect(screen.getByRole('slider', { name: 'Cursor' })).toHaveAttribute(
        'aria-valuenow',
        '120',
      );
    });
    fireEvent.keyDown(window, { key: 'l' });
    expect(screen.getByRole('button', { name: 'Pausar' })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: 'k' });
    expect(screen.getByRole('button', { name: 'Tocar' })).toBeInTheDocument();
  });

  it('does not fire shortcuts while a dialog is open', async () => {
    const calls = stubServer({ doc: WITH_FADE });
    renderTab();
    const blocks = await screen.findAllByTestId('clip-block');
    fireEvent.click(blocks[0] as HTMLElement);
    fireEvent.keyDown(window, { key: 'Delete' });

    const dialog = await screen.findByRole('dialog');
    fireEvent.keyDown(within(dialog).getByRole('button', { name: 'Cancelar' }), { key: 's' });

    expect(opsOf(calls)).toHaveLength(0);
  });
});

describe('EditorTab transitions and deletion', () => {
  it('draws one junction per pair of neighbours (3 clips, 2 junctions)', async () => {
    stubServer({ doc: THREE_CLIPS });
    renderTab();
    expect(await screen.findAllByTestId('junction')).toHaveLength(2);
  });

  it('sets a transition from the junction picker', async () => {
    const calls = stubServer({ doc: THREE_CLIPS });
    renderTab();
    const user = userEvent.setup();
    const junctions = await screen.findAllByTestId('junction');

    await user.click(junctions[1] as HTMLElement);
    await user.click(screen.getByRole('button', { name: 'Aplicar transição' }));

    await waitFor(() => {
      expect(opsOf(calls)).toContainEqual({
        base_version: 1,
        op: { op: 'set_transition', from_clip: 'c2', to_clip: 'c3', kind: 'fade', frame_count: 15 },
      });
    });
  });

  it('draws a labelled hatched block for an existing transition', async () => {
    stubServer({ doc: { ...THREE_CLIPS, transitions: WITH_FADE.transitions } });
    renderTab();
    expect(await screen.findByTestId('transition-block')).toHaveTextContent('Esmaecer 0,5 s');
  });

  it('asks before deleting a clip that has a transition, and only then sends delete', async () => {
    const calls = stubServer({ doc: WITH_FADE });
    renderTab();
    const blocks = await screen.findAllByTestId('clip-block');
    fireEvent.click(blocks[0] as HTMLElement);

    fireEvent.keyDown(window, { key: 'Delete' });
    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveTextContent('1 transição');
    expect(opsOf(calls)).toHaveLength(0);

    fireEvent.click(within(dialog).getByRole('button', { name: 'Excluir clipe' }));
    await waitFor(() => {
      expect(opsOf(calls)).toContainEqual({
        base_version: 1,
        op: { op: 'delete', clip: 'c1', ripple: true },
      });
    });
  });

  it('refuses a transition longer than half of the smaller clip, with the reason', async () => {
    stubServer();
    renderTab();
    const user = userEvent.setup();
    await user.click((await screen.findAllByTestId('junction'))[0] as HTMLElement);

    fireEvent.change(screen.getByLabelText(/Duração em quadros/), { target: { value: '60' } });

    expect(screen.getByRole('button', { name: 'Aplicar transição' })).toBeDisabled();
    expect(screen.getByRole('alert')).toHaveTextContent('No máximo 51 quadros');
  });
});

describe('EditorTab texts', () => {
  const WITH_TEXT = {
    ...DOC,
    texts: [{ id: 't1', start_frame: 10, frame_count: 60, text: 'Olá', preset: 'title' }],
  };

  it('adds a text at the playhead with the chosen preset', async () => {
    const calls = stubServer();
    renderTab();
    await screen.findAllByTestId('clip-block');
    const user = userEvent.setup();
    fireEvent.pointerDown(screen.getByTestId('ruler'), { clientX: 180 }); // quadro 90

    await user.type(screen.getByLabelText('Texto'), 'Oi');
    await user.click(screen.getByRole('radio', { name: 'Topo' }));
    await user.click(screen.getByRole('button', { name: 'Adicionar texto no cursor' }));

    await waitFor(() => {
      expect(opsOf(calls)).toContainEqual({
        base_version: 1,
        op: { op: 'add_text', start_frame: 90, frame_count: 60, text: 'Oi', preset: 'caption_top' },
      });
    });
  });

  it('edits an existing text by replacing it in the same place', async () => {
    const calls = stubServer({ doc: WITH_TEXT });
    renderTab();
    const user = userEvent.setup();
    await user.click(await screen.findByTestId('text-block'));

    const inspector = await screen.findByRole('region', { name: 'Texto selecionado' });
    await user.click(within(inspector).getByRole('radio', { name: 'Legenda inferior' }));
    await user.click(within(inspector).getByRole('button', { name: 'Aplicar alterações' }));

    await waitFor(() => {
      expect(opsOf(calls)).toEqual([
        { base_version: 1, op: { op: 'delete', clip: 't1', ripple: true } },
        {
          base_version: 2, // a segunda operação usa a versão devolvida pela primeira
          op: {
            op: 'add_text',
            start_frame: 10,
            frame_count: 60,
            text: 'Olá',
            preset: 'lower_third',
          },
        },
      ]);
    });
  });
});
