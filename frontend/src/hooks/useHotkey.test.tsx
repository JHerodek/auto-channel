import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { useHotkey } from '@/hooks/useHotkey';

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
