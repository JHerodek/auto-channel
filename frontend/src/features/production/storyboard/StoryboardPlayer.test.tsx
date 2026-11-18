import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { StoryboardPlayer, type StoryboardScene } from './StoryboardPlayer';

function scene(position: number, overrides: Partial<StoryboardScene> = {}): StoryboardScene {
  return {
    scene_id: `s${String(position)}`,
    position,
    section: 'body',
    caption_text: `Legenda ${String(position + 1)}`,
    poster_url: null,
    audio_url: `/api/v1/projects/p1/assets/a${String(position)}/content`,
    audio_duration_s: 2,
    clip_url: null,
    attribution: null,
    ...overrides,
  };
}

describe('StoryboardPlayer', () => {
  let play: ReturnType<typeof vi.spyOn>;
  let pause: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined);
    pause = vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('advances the highlight to scene 2 when the first narration ends', () => {
    const { container } = render(<StoryboardPlayer scenes={[scene(0), scene(1)]} />);

    fireEvent.click(screen.getByRole('button', { name: /reproduzir/i }));
    expect(play).toHaveBeenCalled();
    expect(screen.getByRole('button', { name: /cena 1/i })).toHaveAttribute('aria-current', 'true');

    const audio = container.querySelector('audio');
    expect(audio).not.toBeNull();
    fireEvent.ended(audio as HTMLAudioElement);

    expect(screen.getByRole('button', { name: /cena 2/i })).toHaveAttribute('aria-current', 'true');
    expect(screen.getByRole('button', { name: /cena 1/i })).not.toHaveAttribute('aria-current');
  });

  it('stops at the last scene instead of looping', () => {
    const { container } = render(<StoryboardPlayer scenes={[scene(0)]} />);
    fireEvent.click(screen.getByRole('button', { name: /reproduzir/i }));

    fireEvent.ended(container.querySelector('audio') as HTMLAudioElement);

    expect(screen.getByRole('button', { name: /reproduzir/i })).toBeInTheDocument();
    expect(pause).toHaveBeenCalled();
  });

  it('moves between scenes with the arrow keys', () => {
    render(<StoryboardPlayer scenes={[scene(0), scene(1), scene(2)]} />);
    fireEvent.keyDown(screen.getByRole('region'), { key: 'ArrowRight' });

    expect(screen.getByRole('button', { name: /cena 2/i })).toHaveAttribute('aria-current', 'true');
  });

  it('shows the empty state when there are no scenes', () => {
    render(<StoryboardPlayer scenes={[]} />);
    expect(screen.getByText(/ainda não há cenas/i)).toBeInTheDocument();
  });
});
