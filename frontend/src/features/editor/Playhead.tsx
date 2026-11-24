// Cursor da timeline (F3-T15b, passo 2): uma linha só que cruza régua e todas as trilhas.
// A alça na régua é um `slider` operável: setas ±1 quadro, Shift+setas ±1 s, Home/End; e
// arrastável com pointer events. `aria-valuenow` é em quadros; `aria-valuetext`, em tempo.
import { useRef, type KeyboardEvent, type PointerEvent, type RefObject } from 'react';

import { t } from '@/lib/i18n';

import { RULER_LABEL_HEIGHT } from './layout';
import { frameToPx, pxToFrame, timecode } from './timelineMath';

interface PlayheadProps {
  frame: number;
  zoom: number;
  total: number;
  fps: number;
  /** Elemento cuja borda esquerda é o quadro 0 (para converter o ponteiro em quadro). */
  originRef: RefObject<HTMLElement | null>;
  /** Arrastar: a posição pode grudar nas bordas (snap). */
  onSeek: (frame: number) => void;
  /** Teclado: o quadro pedido, exato (passo a passo não pode grudar). */
  onSeekExact: (frame: number) => void;
}

export function Playhead({
  frame,
  zoom,
  total,
  fps,
  originRef,
  onSeek,
  onSeekExact,
}: PlayheadProps) {
  const dragging = useRef(false);

  function seekTo(next: number) {
    onSeek(Math.min(total, Math.max(0, next)));
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const step = event.shiftKey ? fps : 1;
    let next: number | null = null;
    if (event.key === 'ArrowLeft') next = frame - step;
    else if (event.key === 'ArrowRight') next = frame + step;
    else if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = total;
    if (next === null) return;
    // Quem trata a tecla aqui não a repete no atalho global do editor.
    event.preventDefault();
    onSeekExact(Math.min(total, Math.max(0, next)));
  }

  function onPointerDown(event: PointerEvent<HTMLDivElement>) {
    event.preventDefault();
    event.stopPropagation();
    event.currentTarget.focus();
    event.currentTarget.setPointerCapture(event.pointerId);
    dragging.current = true;
  }

  function onPointerMove(event: PointerEvent<HTMLDivElement>) {
    if (!dragging.current) return;
    const origin = originRef.current;
    if (origin === null) return;
    seekTo(pxToFrame(event.clientX - origin.getBoundingClientRect().left, zoom));
  }

  function onPointerUp() {
    dragging.current = false;
  }

  return (
    <div
      data-testid="playhead"
      className="pointer-events-none absolute top-0 bottom-0 z-20 w-px bg-accent"
      style={{ left: frameToPx(frame, zoom) }}
    >
      <div
        role="slider"
        tabIndex={0}
        aria-label={t('editor.playhead')}
        aria-orientation="horizontal"
        aria-valuemin={0}
        aria-valuemax={total}
        aria-valuenow={frame}
        aria-valuetext={timecode(frame, fps)}
        onKeyDown={onKeyDown}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        className="pointer-events-auto absolute left-1/2 -translate-x-1/2 cursor-ew-resize rounded-sm bg-accent focus-visible:ring-2 focus-visible:ring-text focus-visible:outline-none"
        style={{ top: 0, width: 12, height: RULER_LABEL_HEIGHT - 4 }}
      />
    </div>
  );
}
