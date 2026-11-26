// Régua da timeline (F3-T15a, passo 2): marcas `M:SS`; clicar faz seek.
import { useRef } from 'react';
import type { PointerEvent } from 'react';

import { RULER_LABEL_HEIGHT } from './layout';
import { frameToPx, pxToFrame, rulerTicks, selectRange } from './timelineMath';

/** Deslocamento mínimo (px) para o gesto virar seleção de trecho em vez de um simples clique. */
const DRAG_THRESHOLD_PX = 4;

interface RulerProps {
  total: number;
  zoom: number;
  fps: number;
  onSeek: (frame: number) => void;
  /** Trecho selecionado (em quadros), destacado na régua. */
  range?: { start: number; end: number } | null;
  /** Arrastar na régua seleciona um trecho de até 10 s. */
  onRangeChange?: (range: { start: number; end: number }) => void;
}

export function Ruler({ total, zoom, fps, onSeek, range = null, onRangeChange }: RulerProps) {
  const drag = useRef<{ frame: number; x: number } | null>(null);
  function frameAt(event: PointerEvent<HTMLDivElement>) {
    const rect = event.currentTarget.getBoundingClientRect();
    return Math.min(total, Math.max(0, pxToFrame(event.clientX - rect.left, zoom)));
  }
  function onPointerDown(event: PointerEvent<HTMLDivElement>) {
    const frame = frameAt(event);
    onSeek(frame);
    drag.current = { frame, x: event.clientX };
    // jsdom (testes) não implementa a captura de ponteiro.
    // eslint-disable-next-line @typescript-eslint/no-unnecessary-condition
    event.currentTarget.setPointerCapture?.(event.pointerId);
  }
  function onPointerMove(event: PointerEvent<HTMLDivElement>) {
    const start = drag.current;
    if (!start || !onRangeChange) return;
    if (Math.abs(event.clientX - start.x) < DRAG_THRESHOLD_PX) return;
    onRangeChange(selectRange(start.frame, frameAt(event), total, fps));
  }
  function endDrag() {
    drag.current = null;
  }
  return (
    <div
      role="presentation"
      data-testid="ruler"
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      className="relative cursor-pointer select-none text-xs text-muted"
      style={{ height: RULER_LABEL_HEIGHT }}
    >
      {range ? (
        <div
          data-testid="ruler-range"
          aria-hidden="true"
          className="pointer-events-none absolute inset-y-0 bg-accent opacity-30"
          style={{
            left: frameToPx(range.start, zoom),
            width: frameToPx(range.end - range.start, zoom),
          }}
        />
      ) : null}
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
