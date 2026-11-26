import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { DEFAULT_AUDIO } from '../types';

import { AudioPanel } from './AudioPanel';

describe('AudioPanel', () => {
  it('moving the music slider shows the value but sends one op, only on release', () => {
    const onChange = vi.fn();
    render(<AudioPanel audio={DEFAULT_AUDIO} fps={30} onChange={onChange} />);
    const slider = screen.getByRole('slider', { name: /Volume da trilha/ });

    fireEvent.change(slider, { target: { value: '0.1' } });
    fireEvent.change(slider, { target: { value: '0.18' } });

    expect(onChange).not.toHaveBeenCalled();
    expect(screen.getByTestId('music-volume-value')).toHaveTextContent('18%');

    fireEvent.pointerUp(slider);

    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenCalledWith({ music_volume: 0.18 });
  });

  it('commits a keyboard change on key up and ignores a release without change', () => {
    const onChange = vi.fn();
    render(<AudioPanel audio={DEFAULT_AUDIO} fps={30} onChange={onChange} />);
    const slider = screen.getByRole('slider', { name: /Limiar/ });

    fireEvent.pointerUp(slider);
    expect(onChange).not.toHaveBeenCalled();

    fireEvent.change(slider, { target: { value: '0.2' } });
    fireEvent.keyUp(slider, { key: 'ArrowRight' });
    expect(onChange).toHaveBeenCalledWith({ duck_threshold: 0.2 });
  });

  it('shows the threshold and the intensity as text', () => {
    render(<AudioPanel audio={{ ...DEFAULT_AUDIO, duck_ratio: 4 }} fps={30} onChange={vi.fn()} />);

    expect(screen.getByTestId('duck-threshold-value')).toHaveTextContent('0,05');
    expect(screen.getByTestId('duck-ratio-value')).toHaveTextContent('4,0:1');
  });

  it('the Padrão button is only enabled when the ducking differs from the default', () => {
    const { rerender } = render(<AudioPanel audio={DEFAULT_AUDIO} fps={30} onChange={vi.fn()} />);
    expect(screen.getByRole('button', { name: 'Padrão' })).toBeDisabled();

    rerender(
      <AudioPanel audio={{ ...DEFAULT_AUDIO, duck_ratio: 4 }} fps={30} onChange={vi.fn()} />,
    );
    expect(screen.getByRole('button', { name: 'Padrão' })).toBeEnabled();
  });

  it('fades typed in seconds are sent as frames when the field is left', () => {
    const onChange = vi.fn();
    render(<AudioPanel audio={DEFAULT_AUDIO} fps={30} onChange={onChange} />);
    const field = screen.getByRole('spinbutton', { name: /Fade de saída/ });

    fireEvent.change(field, { target: { value: '1.5' } });
    expect(onChange).not.toHaveBeenCalled();
    fireEvent.blur(field);

    expect(onChange).toHaveBeenCalledWith({ fade_out_frames: 45 });
  });
});
