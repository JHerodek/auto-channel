import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { PreviewPlayer } from './PreviewPlayer';
import { parseDoc } from './types';

const DOC = parseDoc({
  fps: 30,
  clips: [
    { id: 'c1', asset_id: 'a1', scene_id: 's1', start_frame: 0, frame_count: 102, volume: 1 },
    {
      id: 'c2',
      asset_id: 'a2',
      scene_id: 's2',
      start_frame: 102,
      frame_count: 111,
      volume: 0.5,
      in_frame: 30,
    },
  ],
  texts: [{ id: 't1', start_frame: 100, frame_count: 60, text: 'Olá', preset: 'title' }],
  audio: { master_asset_id: 'master1' },
});

function props(overrides: Partial<Parameters<typeof PreviewPlayer>[0]> = {}) {
  return {
    projectId: 'p1',
    doc: DOC,
    proxyByAsset: { a1: 'proxy1', a2: 'proxy2' },
    playhead: 150,
    playing: false,
    onFrame: vi.fn(),
    onEnd: vi.fn(),
    ...overrides,
  };
}

/** `currentTime` gravável e `readyState` controlável (o jsdom não decodifica mídia). */
function controlMedia(element: HTMLMediaElement, state: { time: number; ready: number }) {
  Object.defineProperty(element, 'currentTime', {
    configurable: true,
    get: () => state.time,
    set: (value: number) => {
      state.time = value;
    },
  });
  Object.defineProperty(element, 'readyState', { configurable: true, get: () => state.ready });
}

const play = vi.fn(() => Promise.resolve());
const pause = vi.fn();

beforeEach(() => {
  play.mockClear();
  pause.mockClear();
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockImplementation(play);
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(pause);
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('PreviewPlayer', () => {
  it('plays the proxy of the clip under the playhead', () => {
    const { container } = render(<PreviewPlayer {...props()} />);

    const video = container.querySelector('video');
    expect(video?.getAttribute('src')).toBe('/api/v1/projects/p1/assets/proxy2/content');
  });

  it('says the preview is being prepared when the clip has no proxy yet', () => {
    render(<PreviewPlayer {...props({ proxyByAsset: {} })} />);

    expect(screen.getByText(/Prévia em preparação/)).toBeInTheDocument();
  });

  it('starts and pauses the media element with the playing flag', () => {
    const { rerender } = render(<PreviewPlayer {...props({ playing: false })} />);
    expect(play).not.toHaveBeenCalled();

    rerender(<PreviewPlayer {...props({ playing: true })} />);
    expect(play).toHaveBeenCalled();

    rerender(<PreviewPlayer {...props({ playing: false })} />);
    expect(pause).toHaveBeenCalled();
  });

  it('uses the audio as the clock: timeupdate at 3.4 s puts the playhead on frame 102', () => {
    const onFrame = vi.fn();
    const { container } = render(<PreviewPlayer {...props({ playing: true, onFrame })} />);
    const audio = container.querySelector('audio') as HTMLAudioElement;
    controlMedia(audio, { time: 3.4, ready: 4 });

    fireEvent(audio, new Event('timeupdate'));

    expect(onFrame).toHaveBeenCalledWith(102);
  });

  it('stops when the master audio ends', () => {
    const onEnd = vi.fn();
    const { container } = render(<PreviewPlayer {...props({ playing: true, onEnd })} />);

    fireEvent(container.querySelector('audio') as HTMLAudioElement, new Event('ended'));

    expect(onEnd).toHaveBeenCalled();
  });

  it('seeks the video to the clip entry point plus the position inside the clip', () => {
    const { container, rerender } = render(<PreviewPlayer {...props()} />);
    const video = container.querySelector('video') as HTMLVideoElement;
    const state = { time: 0, ready: 4 };
    controlMedia(video, state);

    // c2 começa no quadro 102 e a fonte entra no quadro 30: quadro 150 = (150-102+30)/30 s
    rerender(<PreviewPlayer {...props({ playhead: 150 })} />);
    rerender(<PreviewPlayer {...props({ playhead: 151 })} />);

    expect(state.time).toBeCloseTo((151 - 102 + 30) / 30, 5);
  });

  it('waits for loadedmetadata before setting currentTime', () => {
    const state = { time: 0, ready: 0 };
    const { container, rerender } = render(<PreviewPlayer {...props({ playhead: 140 })} />);
    const video = container.querySelector('video') as HTMLVideoElement;
    controlMedia(video, state);

    rerender(<PreviewPlayer {...props({ playhead: 141 })} />);
    expect(state.time).toBe(0);

    state.ready = 1;
    fireEvent(video, new Event('loadedmetadata'));
    expect(state.time).toBeCloseTo((141 - 102 + 30) / 30, 5);
  });

  it('applies the clip volume to the master audio', () => {
    const { container } = render(<PreviewPlayer {...props({ playhead: 150 })} />);
    expect((container.querySelector('audio') as HTMLAudioElement).volume).toBe(0.5);
  });

  it('shows the active text with a size relative to the frame and the approximate notice', () => {
    render(<PreviewPlayer {...props({ playhead: 110 })} />);

    expect(screen.getByTestId('preview-text')).toHaveTextContent('Olá');
    expect(screen.getByTestId('preview-approx')).toHaveTextContent(/aproximada/);
  });

  it('shows no text outside its interval', () => {
    render(<PreviewPlayer {...props({ playhead: 20 })} />);

    expect(screen.queryByTestId('preview-text')).toBeNull();
  });
});
