import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { PreviewPlayer } from './PreviewPlayer';
import { parseDoc } from './types';

const DOC = parseDoc({
  fps: 30,
  clips: [
    { id: 'c1', asset_id: 'a1', scene_id: 's1', start_frame: 0, frame_count: 102, volume: 1 },
    { id: 'c2', asset_id: 'a2', scene_id: 's2', start_frame: 102, frame_count: 111, volume: 1 },
  ],
});

function props(overrides: Partial<Parameters<typeof PreviewPlayer>[0]> = {}) {
  return {
    projectId: 'p1',
    doc: DOC,
    proxyByAsset: { a1: 'proxy1', a2: 'proxy2' },
    playhead: 150,
    playing: false,
    onAdvance: vi.fn(),
    onEnd: vi.fn(),
    ...overrides,
  };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('PreviewPlayer', () => {
  it('plays the proxy of the clip under the playhead', () => {
    const { container } = render(<PreviewPlayer {...props()} />);

    const video = container.querySelector('video');
    expect(video).not.toBeNull();
    expect(video?.getAttribute('src')).toBe('/api/v1/projects/p1/assets/proxy2/content');
  });

  it('says the preview is being prepared when the clip has no proxy yet', () => {
    render(<PreviewPlayer {...props({ proxyByAsset: {} })} />);

    expect(screen.getByText(/Prévia em preparação/)).toBeInTheDocument();
  });

  it('starts and pauses the media element with the playing flag', () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined);
    const pause = vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined);
    const { rerender } = render(<PreviewPlayer {...props({ playing: false })} />);
    expect(play).not.toHaveBeenCalled();

    rerender(<PreviewPlayer {...props({ playing: true })} />);
    expect(play).toHaveBeenCalled();

    rerender(<PreviewPlayer {...props({ playing: false })} />);
    expect(pause).toHaveBeenCalled();
  });
});
