// Bloco de texto na trilha de texto (F3-T17, passo 1): arrastar move (to_frame) e as alças
// aparam, com snap e guia. Como no clipe, a mudança é uma operação só ao soltar; durante o gesto
// é prévia visual. Teclado: ←/→ movem 1 quadro (Shift: 1 s), Delete exclui, Enter seleciona.
import { useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';

import { t } from '@/lib/i18n';

import { snapFrame, snapSpan } from '../snap';
import { frameToPx, secondsLabel } from '../timelineMath';
import type { TimelineText } from '../types';

interface TextBlockProps {
  text: TimelineText;
  fps: number;
  zoom: number;
  selected: boolean;
  /** Quadros aos quais o texto gruda (sem ele mesmo nem o cursor). */
  snapTargets: number[];
  onSelect: () => void;
  onMove: (toFrame: number) => void;
  onTrim: (edge: 'start' | 'end', deltaFrames: number) => void;
  onDelete: () => void;
  onGuide: (frame: number | null) => void;
}

interface Gesture {
  kind: 'move' | 'start' | 'end';
  startX: number;
  /** Deslocamento em quadros inteiros, já com o snap. */
  frames: number;
}

const HANDLE_CLASS = 'h-full w-2 shrink-0 cursor-ew-resize bg-accent/60';

export function TextBlock(props: TextBlockProps) {
  const { text, fps, zoom, selected, snapTargets, onSelect, onMove, onTrim, onDelete, onGuide } =
    props;
  const [gesture, setGesture] = useState<Gesture | null>(null);
  const ref = useRef<Gesture | null>(null);
  const px = frameToPx(gesture?.frames ?? 0, zoom);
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
    const next: Gesture = { kind, startX: event.clientX, frames: 0 };
    ref.current = next;
    setGesture(next);
  }

  /** Deslocamento em quadros e quadro da guia, já com o snap. */
  function resolveGesture(kind: Gesture['kind'], raw: number) {
    if (kind === 'move') {
      const snapped = snapSpan(text.start_frame + raw, text.frame_count, snapTargets, zoom);
      return { frames: snapped.start - text.start_frame, guide: snapped.guide };
    }
    const edge = kind === 'start' ? text.start_frame : text.start_frame + text.frame_count;
    const snapped = snapFrame(edge + raw, snapTargets, zoom);
    return { frames: snapped.frame - edge, guide: snapped.snapped ? snapped.frame : null };
  }

  function move(event: PointerEvent<HTMLElement>) {
    const current = ref.current;
    if (current === null) return;
    const raw = Math.round((event.clientX - current.startX) / zoom);
    const { frames, guide } = resolveGesture(current.kind, raw);
    onGuide(guide);
    const next = { ...current, frames };
    ref.current = next;
    setGesture(next);
  }

  function end() {
    const current = ref.current;
    ref.current = null;
    setGesture(null);
    onGuide(null);
    if (current === null) return;
    if (current.frames === 0) {
      if (current.kind === 'move') onSelect();
      return;
    }
    if (current.kind === 'move') onMove(Math.max(0, text.start_frame + current.frames));
    else onTrim(current.kind, current.frames);
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.target !== event.currentTarget) return;
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      onSelect();
    } else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      event.preventDefault();
      const step = event.shiftKey ? fps : 1;
      onMove(Math.max(0, text.start_frame + (event.key === 'ArrowLeft' ? -step : step)));
    } else if (event.key === 'Delete' || event.key === 'Backspace') {
      event.preventDefault();
      onDelete();
    }
  }

  return (
    <div
      role="button"
      tabIndex={0}
      aria-pressed={selected}
      aria-label={`${t('editor.text.label')}: ${text.text}, ${secondsLabel(text.frame_count, fps)}`}
      data-testid="text-block"
      onPointerDown={(event) => {
        begin('move', event);
      }}
      onPointerMove={move}
      onPointerUp={end}
      onKeyDown={onKeyDown}
      className={`absolute top-1 bottom-1 flex cursor-grab items-center overflow-hidden rounded-md border text-xs text-text focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none ${
        selected ? 'border-accent bg-accent/20' : 'border-border bg-surface'
      }`}
      style={{ left, width: Math.max(width, 2) }}
    >
      <span
        aria-hidden="true"
        data-testid="text-trim-start"
        onPointerDown={(event) => {
          begin('start', event);
        }}
        className={HANDLE_CLASS}
      />
      <span className="truncate px-2">{text.text}</span>
      <span
        aria-hidden="true"
        data-testid="text-trim-end"
        onPointerDown={(event) => {
          begin('end', event);
        }}
        className={`${HANDLE_CLASS} ml-auto`}
      />
    </div>
  );
}
