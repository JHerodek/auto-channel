// Régua da timeline (F3-T15a, passo 2): marcas `M:SS`; clicar faz seek.
import type { PointerEvent } from 'react';

import { RULER_LABEL_HEIGHT } from './layout';
import { frameToPx, pxToFrame, rulerTicks } from './timelineMath';

interface RulerProps {
  total: number;
  zoom: number;
  fps: number;
  onSeek: (frame: number) => void;
}

export function Ruler({ total, zoom, fps, onSeek }: RulerProps) {
  function seekFromPointer(event: PointerEvent<HTMLDivElement>) {
    const rect = event.currentTarget.getBoundingClientRect();
    const frame = pxToFrame(event.clientX - rect.left, zoom);
    onSeek(Math.min(total, Math.max(0, frame)));
  }
  return (
    <div
      role="presentation"
      data-testid="ruler"
      onPointerDown={seekFromPointer}
      className="relative cursor-pointer select-none text-xs text-muted"
      style={{ height: RULER_LABEL_HEIGHT }}
    >
      {rulerTicks(total, zoom, fps).map((tick) => (
        <span
          key={tick.frame}
          className="absolute top-0 border-l border-border pl-1"
          style={{ left: frameToPx(tick.frame, zoom) }}
        >
          {tick.label}
        </span>
      ))}
    </div>
  );
}
