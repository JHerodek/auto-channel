import { act, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { TOAST_MS, ToastProvider, useToast } from './Toaster';

function Trigger() {
  const toast = useToast();
  return (
    <button
      type="button"
      onClick={() => {
        toast.show('Salvo', 'success');
      }}
    >
      avisar
    </button>
  );
}

afterEach(() => {
  vi.useRealTimers();
});

describe('Toaster', () => {
  it('shows a toast and removes it after the timeout', () => {
    vi.useFakeTimers();
    render(
      <ToastProvider>
        <Trigger />
      </ToastProvider>,
    );
    act(() => {
      screen.getByRole('button', { name: 'avisar' }).click();
    });
    expect(screen.getByRole('status')).toHaveTextContent('Salvo');
    act(() => {
      vi.advanceTimersByTime(TOAST_MS + 10);
    });
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('is a no-op without the provider', () => {
    render(<Trigger />);
    act(() => {
      screen.getByRole('button', { name: 'avisar' }).click();
    });
    expect(screen.queryByRole('status')).toBeNull();
  });
});
