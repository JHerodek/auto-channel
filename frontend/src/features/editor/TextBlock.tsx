// Bloco de texto na trilha de texto (F3-T17, passo 1): arrastar move (to_frame) e as alças
// aparam. Como no clipe, a mudança é uma operação só ao soltar; durante o gesto é prévia visual.
import { useRef, useState, type PointerEvent } from 'react';

import { t } from '@/lib/i18n';

import { frameToPx, secondsLabel } from './timelineMath';
import type { TimelineText } from './types';

interface TextBlockProps {
  text: TimelineText;
  fps: number;
  zoom: number;
  onMove: (toFrame: number) => void;
  onTrim: (edge: 'start' | 'end', deltaFrames: number) => void;
}

interface Gesture {
  kind: 'move' | 'start' | 'end';
  startX: number;
  px: number;
}

export function TextBlock({ text, fps, zoom, onMove, onTrim }: TextBlockProps) {
  const [gesture, setGesture] = useState<Gesture | null>(null);
  const ref = useRef<Gesture | null>(null);
  const px = gesture?.px ?? 0;
  const left =
    frameToPx(text.start_frame, zoom) +
    (gesture?.kind === 'move' || gesture?.kind === 'start' ? px : 0);
  const baseWidth = frameToPx(text.frame_count, zoom);
  const width =
    gesture?.kind === 'start'
      ? baseWidth - px
      : gesture?.kind === 'end'
        ? baseWidth + px
        : baseWidth;

  function begin(kind: Gesture['kind'], event: PointerEvent<HTMLElement>) {
    event.stopPropagation();
    event.currentTarget.setPointerCapture(event.pointerId);
    const next: Gesture = { kind, startX: event.clientX, px: 0 };
    ref.current = next;
    setGesture(next);
  }

  function move(event: PointerEvent<HTMLElement>) {
    const current = ref.current;
    if (current === null) return;
    const next = { ...current, px: event.clientX - current.startX };
    ref.current = next;
    setGesture(next);
  }

  function end() {
    const current = ref.current;
    ref.current = null;
    setGesture(null);
    if (current === null) return;
    const frames = Math.round(current.px / zoom);
    if (frames === 0) return;
    if (current.kind === 'move') onMove(Math.max(0, text.start_frame + frames));
    else if (current.kind === 'start') onTrim('start', frames);
    else onTrim('end', frames);
  }

  return (
    <div
      role="button"
      tabIndex={0}
      aria-label={`${t('editor.text.label')}: ${text.text}, ${secondsLabel(text.frame_count, fps)}`}
      data-testid="text-block"
      onPointerDown={(event) => {
        begin('move', event);
      }}
      onPointerMove={move}
      onPointerUp={end}
      className="absolute top-1 bottom-1 flex cursor-grab items-center overflow-hidden rounded-md border border-border bg-surface text-xs text-text focus:outline-none focus-visible:ring-2"
      style={{ left, width: Math.max(width, 2) }}
    >
      <span
        aria-hidden="true"
        data-testid="text-trim-start"
        onPointerDown={(event) => {
          begin('start', event);
        }}
        className="h-full w-2 cursor-ew-resize bg-accent/40"
      />
      <span className="truncate px-2">{text.text}</span>
      <span
        aria-hidden="true"
        data-testid="text-trim-end"
        onPointerDown={(event) => {
          begin('end', event);
        }}
        className="ml-auto h-full w-2 cursor-ew-resize bg-accent/40"
      />
    </div>
  );
}
