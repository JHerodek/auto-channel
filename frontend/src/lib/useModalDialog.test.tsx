import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { StrictMode, useState } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { useModalDialog } from '@/lib/useModalDialog';

function Host({ onClose }: { onClose: () => void }) {
  const ref = useModalDialog(onClose);
  return (
    <dialog ref={ref} aria-label="teste">
      <button type="button">dentro</button>
    </dialog>
  );
}

function Toggle({ onClose }: { onClose: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        type="button"
        onClick={() => {
          setOpen(true);
        }}
      >
        abrir
      </button>
      {open ? (
        <Host
          onClose={() => {
            setOpen(false);
            onClose();
          }}
        />
      ) : null}
    </>
  );
}

describe('useModalDialog', () => {
  it('opens the dialog and keeps it open under StrictMode (effect runs, cleans and runs again)', () => {
    const onClose = vi.fn();
    render(
      <StrictMode>
        <Host onClose={onClose} />
      </StrictMode>,
    );

    expect(screen.getByRole('dialog', { name: 'teste' })).toHaveAttribute('open');
    expect(onClose).not.toHaveBeenCalled();
  });

  it('tells the parent when the dialog closes (Esc or native close)', () => {
    const onClose = vi.fn();
    render(<Host onClose={onClose} />);
    const dialog = screen.getByRole('dialog', { name: 'teste' });

    dialog.removeAttribute('open');
    dialog.dispatchEvent(new Event('close'));

    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('returns the focus to the trigger after unmounting', async () => {
    const onClose = vi.fn();
    render(<Toggle onClose={onClose} />);
    const trigger = screen.getByRole('button', { name: 'abrir' });
    await userEvent.click(trigger);
    const dialog = screen.getByRole('dialog', { name: 'teste' });

    dialog.dispatchEvent(new Event('close'));

    await vi.waitFor(() => {
      expect(trigger).toHaveFocus();
    });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
