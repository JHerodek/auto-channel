import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { DEFAULT_AUDIO } from '../types';

import { AudioPanel } from './AudioPanel';

describe('AudioPanel', () => {
  it('moving the music slider sends only the music volume', () => {
    const onChange = vi.fn();
    render(<AudioPanel audio={DEFAULT_AUDIO} fps={30} onChange={onChange} />);

    fireEvent.change(screen.getByRole('slider', { name: /Volume da trilha/ }), {
      target: { value: '0.18' },
    });

    expect(onChange).toHaveBeenCalledWith({ music_volume: 0.18 });
    expect(screen.getByTestId('music-volume-value')).toHaveTextContent('25%');
  });

  it('the Padrão button is only enabled when the ducking differs from the default', () => {
    const { rerender } = render(<AudioPanel audio={DEFAULT_AUDIO} fps={30} onChange={vi.fn()} />);
    expect(screen.getByRole('button', { name: 'Padrão' })).toBeDisabled();

    rerender(
      <AudioPanel audio={{ ...DEFAULT_AUDIO, duck_ratio: 4 }} fps={30} onChange={vi.fn()} />,
    );
    expect(screen.getByRole('button', { name: 'Padrão' })).toBeEnabled();
  });

  it('fades typed in seconds are sent as frames', () => {
    const onChange = vi.fn();
    render(<AudioPanel audio={DEFAULT_AUDIO} fps={30} onChange={onChange} />);

    fireEvent.change(screen.getByRole('spinbutton', { name: /Fade de saída/ }), {
      target: { value: '1.5' },
    });

    expect(onChange).toHaveBeenCalledWith({ fade_out_frames: 45 });
  });
});
