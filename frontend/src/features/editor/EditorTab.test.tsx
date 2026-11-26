import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { axe } from 'jest-axe';

import { BASE, renderTab, stubServer } from './testServer';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('EditorTab timeline', () => {
  it('draws one block per clip with width = frames × px/frame, and zoom − halves it', async () => {
    stubServer();
    renderTab();
    const user = userEvent.setup();
    const blocks = await screen.findAllByTestId('clip-block');
    // zoom padrão 2 px/quadro
    expect(blocks[0]).toHaveStyle({ width: '204px' });
    expect(blocks[1]).toHaveStyle({ width: '222px' });

    await user.click(screen.getByRole('button', { name: 'Afastar' }));
    expect(screen.getByTestId('zoom-label')).toHaveTextContent('1 px/quadro');
    expect((await screen.findAllByTestId('clip-block'))[0]).toHaveStyle({ width: '102px' });
    expect((await screen.findAllByTestId('clip-block'))[1]).toHaveStyle({ width: '111px' });
  });

  it('moves the playhead when the ruler is clicked (snapped to a clip border)', async () => {
    stubServer();
    renderTab();
    await screen.findAllByTestId('clip-block');

    // 204 px a 2 px/quadro = quadro 102, que é a borda entre os clipes
    fireEvent.pointerDown(screen.getByTestId('ruler'), { clientX: 204 });

    await waitFor(() => {
      expect(screen.getByRole('slider', { name: 'Cursor' })).toHaveAttribute(
        'aria-valuenow',
        '102',
      );
    });
  });
});

describe('EditorTab operations', () => {
  it('splits the clip under the playhead with the S key', async () => {
    const calls = stubServer();
    renderTab();
    await screen.findAllByTestId('clip-block');
    fireEvent.pointerDown(screen.getByTestId('ruler'), { clientX: 300 }); // quadro 150, no c2
    await waitFor(() => {
      expect(screen.getByRole('slider', { name: 'Cursor' })).toHaveAttribute(
        'aria-valuenow',
        '150',
      );
    });

    fireEvent.keyDown(window, { key: 's' });

    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'POST',
        path: `${BASE}/ops`,
        body: { base_version: 1, op: { op: 'split', clip: 'c2', at_frame: 150 } },
      });
    });
  });

  it('undoes with Ctrl+Z', async () => {
    const calls = stubServer();
    renderTab();
    await screen.findAllByTestId('clip-block');

    fireEvent.keyDown(window, { key: 'z', ctrlKey: true });

    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'POST',
        path: `${BASE}/actions/undo`,
        body: { base_version: 1 },
      });
    });
  });

  it('deletes the selected clip with ripple', async () => {
    const calls = stubServer();
    renderTab();
    const blocks = await screen.findAllByTestId('clip-block');
    fireEvent.click(blocks[0] as HTMLElement);

    fireEvent.keyDown(window, { key: 'Delete' });

    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'POST',
        path: `${BASE}/ops`,
        body: { base_version: 1, op: { op: 'delete', clip: 'c1', ripple: true } },
      });
    });
  });

  it('sends one set_volume when the volume field is committed', async () => {
    const calls = stubServer();
    renderTab();
    const blocks = await screen.findAllByTestId('clip-block');
    fireEvent.click(blocks[1] as HTMLElement);
    const volume = screen.getByLabelText('Volume (0 a 2)');

    fireEvent.change(volume, { target: { value: '0.5' } });
    fireEvent.blur(volume);

    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'POST',
        path: `${BASE}/ops`,
        body: { base_version: 1, op: { op: 'set_volume', clip: 'c2', volume: 0.5 } },
      });
    });
  });

  it('shortcuts do not fire while typing in the text field', async () => {
    const calls = stubServer();
    renderTab();
    await screen.findAllByTestId('clip-block');
    const field = screen.getByLabelText('Texto');
    const user = userEvent.setup();

    await user.click(field);
    await user.type(field, 'sss');

    expect(calls.filter((call) => call.path === `${BASE}/ops`)).toHaveLength(0);
    expect(field).toHaveValue('sss');
  });

  it('shows the saved versions in the save indicator', async () => {
    stubServer();
    renderTab();
    await screen.findAllByTestId('clip-block');

    expect(await screen.findByText(/Versões \(1\)/)).toBeInTheDocument();
  });

  it('shows the server reason when an operation is refused, and sends it only once', async () => {
    const calls = stubServer({ opStatus: 422 });
    renderTab();
    const blocks = await screen.findAllByTestId('clip-block');
    fireEvent.click(blocks[0] as HTMLElement);

    fireEvent.keyDown(window, { key: '[', code: 'BracketLeft' }); // aparar 1 quadro do início

    expect(await screen.findByText('o clipe zeraria', { exact: false })).toBeInTheDocument();
    expect(calls.filter((call) => call.path === `${BASE}/ops`)).toHaveLength(1);
  });
});

describe('EditorTab refused trim', () => {
  it('returns the clip to its original width when the server answers 422', async () => {
    const calls = stubServer({ opStatus: 422 });
    HTMLElement.prototype.setPointerCapture = vi.fn();
    renderTab();
    const blocks = await screen.findAllByTestId('clip-block');
    expect(blocks[1]).toHaveStyle({ width: '222px' });

    const handle = within(blocks[1] as HTMLElement).getByTestId('trim-end');
    fireEvent.pointerDown(handle, { pointerId: 1, clientX: 100 });
    fireEvent.pointerMove(handle, { pointerId: 1, clientX: 76 }); // -24 px = -12 quadros
    expect(blocks[1]).toHaveStyle({ width: '198px' });
    fireEvent.pointerUp(handle, { pointerId: 1 });

    expect(await screen.findByText('o clipe zeraria', { exact: false })).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getAllByTestId('clip-block')[1] as HTMLElement).toHaveStyle({
        width: '222px',
      });
    });
    expect(calls.filter((call) => call.path === `${BASE}/ops`)).toHaveLength(1);
  });
});

describe('EditorTab accessibility', () => {
  it('has no axe violations once the timeline is loaded', async () => {
    stubServer();
    const { container } = renderTab();
    await screen.findAllByTestId('clip-block');

    expect(await axe(container)).toHaveNoViolations();
  });
});
