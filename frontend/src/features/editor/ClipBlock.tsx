// Bloco de clipe na trilha de vídeo (F3-T15a, passo 3; F3-T16a passo 2; F3-T16b passo 1).
// Arrastar move (dnd-kit). As alças de borda aparam: durante o arrasto só há prévia visual;
// ao soltar sai UMA operação `trim` com o delta em quadros inteiros.
import { useDraggable } from '@dnd-kit/core';
import { CSS } from '@dnd-kit/utilities';
import { useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';

import { t } from '@/lib/i18n';

import { clipWidthPx, frameToPx, secondsLabel } from './timelineMath';
import type { TimelineClip } from './types';

export type TrimEdge = 'start' | 'end';

interface ClipBlockProps {
  clip: TimelineClip;
  index: number;
  fps: number;
  zoom: number;
  selected: boolean;
  onSelect: () => void;
  onTrim: (edge: TrimEdge, deltaFrames: number) => void;
}

interface TrimDrag {
  edge: TrimEdge;
  startX: number;
  px: number;
}

export function ClipBlock({ clip, index, fps, zoom, selected, onSelect, onTrim }: ClipBlockProps) {
  const { attributes, listeners, setNodeRef, transform } = useDraggable({ id: clip.id });
  const [trim, setTrim] = useState<TrimDrag | null>(null);
  const trimRef = useRef<TrimDrag | null>(null);

  // Prévia visual do aparo: só a tela muda; o documento só muda na resposta do servidor.
  const previewPx = trim?.px ?? 0;
  const baseLeft = frameToPx(clip.start_frame, zoom);
  const baseWidth = clipWidthPx(clip.frame_count, zoom);
  const left = trim?.edge === 'start' ? baseLeft + previewPx : baseLeft;
  const width =
    trim?.edge === 'start'
      ? baseWidth - previewPx
      : trim?.edge === 'end'
        ? baseWidth + previewPx
        : baseWidth;

  function startTrim(edge: TrimEdge, event: PointerEvent<HTMLSpanElement>) {
    event.stopPropagation();
    event.currentTarget.setPointerCapture(event.pointerId);
    const state: TrimDrag = { edge, startX: event.clientX, px: 0 };
    trimRef.current = state;
    setTrim(state);
  }

  function moveTrim(event: PointerEvent<HTMLSpanElement>) {
    const current = trimRef.current;
    if (current === null) return;
    const next = { ...current, px: event.clientX - current.startX };
    trimRef.current = next;
    setTrim(next);
  }

  function endTrim() {
    const current = trimRef.current;
    trimRef.current = null;
    setTrim(null);
    if (current === null) return;
    const delta = Math.round(current.px / zoom);
    if (delta !== 0) onTrim(current.edge, delta);
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Enter') {
      event.preventDefault();
      onSelect();
    }
  }

  const label = `${t('editor.clip.label')} ${String(index + 1)}, ${secondsLabel(clip.frame_count, fps)}`;
  return (
    <div
      ref={setNodeRef}
      {...attributes}
      {...listeners}
      role="button"
      tabIndex={0}
      aria-pressed={selected}
      aria-label={label}
      data-testid="clip-block"
      onClick={onSelect}
      onKeyDown={onKeyDown}
      style={{
        left,
        width: Math.max(width, 2),
        transform: CSS.Translate.toString(transform),
      }}
      className={`absolute top-1 bottom-1 flex cursor-grab items-center overflow-hidden rounded-md border text-xs text-text focus:outline-none focus-visible:ring-2 ${
        selected ? 'border-accent bg-accent/20' : 'border-border bg-surface'
      }`}
    >
      <span
        aria-hidden="true"
        data-testid="trim-start"
        onPointerDown={(event) => {
          startTrim('start', event);
        }}
        onPointerMove={moveTrim}
        onPointerUp={endTrim}
        className="h-full w-2 cursor-ew-resize bg-accent/40"
      />
      <span className="truncate px-2">{label}</span>
      <span
        aria-hidden="true"
        data-testid="trim-end"
        onPointerDown={(event) => {
          startTrim('end', event);
        }}
        onPointerMove={moveTrim}
        onPointerUp={endTrim}
        className="ml-auto h-full w-2 cursor-ew-resize bg-accent/40"
      />
    </div>
  );
}
