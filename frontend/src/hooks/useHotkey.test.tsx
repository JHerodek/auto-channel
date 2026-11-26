import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { useHotkey, useKeyHandler } from '@/hooks/useHotkey';

const KEYS = ['?', 'F1'];

function Harness({ onKey }: { onKey: () => void }) {
  useHotkey(KEYS, onKey);
  return (
    <>
      <input aria-label="campo" />
      <div contentEditable suppressContentEditableWarning aria-label="editor" />
      <button type="button">botão</button>
    </>
  );
}

describe('useHotkey', () => {
  it('dispara com a tecla fora de campos', () => {
    const onKey = vi.fn();
    render(<Harness onKey={onKey} />);

    fireEvent.keyDown(screen.getByRole('button'), { key: '?' });
    fireEvent.keyDown(window, { key: 'F1' });

    expect(onKey).toHaveBeenCalledTimes(2);
  });

  it('não dispara ao digitar em campo de texto nem em área editável', () => {
    const onKey = vi.fn();
    render(<Harness onKey={onKey} />);

    fireEvent.keyDown(screen.getByLabelText('campo'), { key: '?' });
    const editor = screen.getByLabelText('editor');
    Object.defineProperty(editor, 'isContentEditable', { value: true });
    fireEvent.keyDown(editor, { key: '?' });

    expect(onKey).not.toHaveBeenCalled();
  });

  it('não dispara com Ctrl, Alt ou Meta', () => {
    const onKey = vi.fn();
    render(<Harness onKey={onKey} />);

    fireEvent.keyDown(window, { key: 'F1', ctrlKey: true });
    fireEvent.keyDown(window, { key: '?', altKey: true });
    fireEvent.keyDown(window, { key: '?', metaKey: true });

    expect(onKey).not.toHaveBeenCalled();
  });
});

function KeyHarness({ handler }: { handler: (event: KeyboardEvent) => boolean }) {
  useKeyHandler(handler);
  return (
    <>
      <input aria-label="campo" />
      <div role="dialog" aria-modal="true">
        <button type="button">dentro</button>
      </div>
    </>
  );
}

describe('useKeyHandler', () => {
  it('passes modified keys and cancels the default when handled', () => {
    const handler = vi.fn(() => true);
    render(<KeyHarness handler={handler} />);

    const event = new KeyboardEvent('keydown', { key: 'z', ctrlKey: true, cancelable: true });
    window.dispatchEvent(event);

    expect(handler).toHaveBeenCalledTimes(1);
    expect(event.defaultPrevented).toBe(true);
  });

  it('is silent inside text fields and dialogs', () => {
    const handler = vi.fn(() => true);
    render(<KeyHarness handler={handler} />);

    fireEvent.keyDown(screen.getByLabelText('campo'), { key: 's' });
    fireEvent.keyDown(screen.getByRole('button', { name: 'dentro' }), { key: 's' });

    expect(handler).not.toHaveBeenCalled();
  });
});
