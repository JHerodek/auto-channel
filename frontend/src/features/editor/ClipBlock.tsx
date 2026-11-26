// Bloco de clipe na trilha de vídeo (F3-T15a, passo 3; F3-T16a passo 2; F3-T16b passo 1).
// Arrastar move (dnd-kit, mouse ou teclado). As alças de borda aparam: durante o arrasto só há
// prévia visual (com snap e guia); ao soltar sai UMA operação `trim` com o delta em quadros
// inteiros. Os limites são validados por quem recebe o `onTrim`.
import { useDraggable } from '@dnd-kit/core';
import { CSS } from '@dnd-kit/utilities';
import { useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';

import { t } from '@/lib/i18n';

import { TRACK_HEIGHT } from './layout';
import { snapFrame } from './snap';
import { clipWidthPx, frameToPx, secondsLabel } from './timelineMath';
import { thumbTiles, type SpriteManifest } from './thumbnails';
import type { TimelineClip } from './types';

export type TrimEdge = 'start' | 'end';

export interface ClipThumbs {
  src: string;
  sprite: SpriteManifest;
}

interface ClipBlockProps {
  clip: TimelineClip;
  index: number;
  fps: number;
  zoom: number;
  selected: boolean;
  thumbs: ClipThumbs | null;
  /** Quadros aos quais as bordas grudam (já sem o próprio clipe nem o cursor). */
  snapTargets: number[];
  onSelect: () => void;
  onTrim: (edge: TrimEdge, deltaFrames: number) => void;
  onGuide: (frame: number | null) => void;
}

interface TrimDrag {
  edge: TrimEdge;
  startX: number;
  /** Deslocamento da borda, em quadros inteiros (depois do snap). */
  frames: number;
}

const HANDLE_CLASS =
  'h-full w-2 shrink-0 cursor-ew-resize bg-accent/60 focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none';

export function ClipBlock(props: ClipBlockProps) {
  const { clip, index, fps, zoom, selected, thumbs, snapTargets, onSelect, onTrim, onGuide } =
    props;
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: clip.id,
    attributes: { roleDescription: t('editor.dnd.roleDescription') },
  });
  const [trim, setTrim] = useState<TrimDrag | null>(null);
  const trimRef = useRef<TrimDrag | null>(null);

  // Prévia visual do aparo: só a tela muda; o documento só muda na resposta do servidor.
  const previewPx = frameToPx(trim?.frames ?? 0, zoom);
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
    const state: TrimDrag = { edge, startX: event.clientX, frames: 0 };
    trimRef.current = state;
    setTrim(state);
  }

  function moveTrim(event: PointerEvent<HTMLSpanElement>) {
    const current = trimRef.current;
    if (current === null) return;
    const edgeFrame =
      current.edge === 'start' ? clip.start_frame : clip.start_frame + clip.frame_count;
    const raw = edgeFrame + Math.round((event.clientX - current.startX) / zoom);
    const snapped = snapFrame(raw, snapTargets, zoom);
    onGuide(snapped.snapped ? snapped.frame : null);
    const next = { ...current, frames: snapped.frame - edgeFrame };
    trimRef.current = next;
    setTrim(next);
  }

  function endTrim() {
    const current = trimRef.current;
    trimRef.current = null;
    setTrim(null);
    onGuide(null);
    if (current === null) return;
    if (current.frames !== 0) onTrim(current.edge, current.frames);
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    // Quem gerencia o teclado do arrasto (dnd-kit) roda primeiro; Enter e Espaço selecionam.
    listeners?.onKeyDown?.(event);
    if (event.target !== event.currentTarget) return;
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      onSelect();
    }
  }

  const label = `${t('editor.clip.label')} ${String(index + 1)}, ${secondsLabel(clip.frame_count, fps)}`;
  const tiles = thumbs
    ? thumbTiles(thumbs.sprite, {
        widthPx: Math.max(width, 2),
        heightPx: TRACK_HEIGHT - 10,
        zoom,
        fps,
        inFrame: clip.in_frame,
      })
    : null;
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
      data-dragging={isDragging ? 'true' : undefined}
      onClick={onSelect}
      onKeyDown={onKeyDown}
      style={{
        left,
        width: Math.max(width, 2),
        transform: CSS.Translate.toString(transform),
      }}
      className={`absolute top-1 bottom-1 flex cursor-grab items-center overflow-hidden rounded-md border text-xs text-text focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none ${
        selected ? 'border-accent bg-accent/20' : 'border-border bg-surface'
      } ${isDragging ? 'z-10 opacity-80' : ''}`}
    >
      {thumbs && tiles ? (
        <span aria-hidden="true" data-testid="clip-thumbs" className="absolute inset-0 opacity-60">
          {tiles.tiles.map((tile) => (
            <span
              key={tile.left}
              className="absolute top-0 bottom-0"
              style={{
                left: tile.left,
                width: tile.width,
                backgroundImage: `url(${thumbs.src})`,
                backgroundSize: `${String(tiles.sheetWidth)}px 100%`,
                backgroundPosition: `${String(tile.offsetX)}px 0`,
              }}
            />
          ))}
        </span>
      ) : null}
      <span
        aria-hidden="true"
        data-testid="trim-start"
        onPointerDown={(event) => {
          startTrim('start', event);
        }}
        onPointerMove={moveTrim}
        onPointerUp={endTrim}
        className={`${HANDLE_CLASS} relative`}
      />
      <span className="relative truncate rounded bg-surface/80 px-2">{label}</span>
      <span
        aria-hidden="true"
        data-testid="trim-end"
        onPointerDown={(event) => {
          startTrim('end', event);
        }}
        onPointerMove={moveTrim}
        onPointerUp={endTrim}
        className={`${HANDLE_CLASS} relative ml-auto`}
      />
    </div>
  );
}
