// Palco da timeline (F3-T15a, passos 2-3; F3-T15b, passos 2 e 4): régua com seek, UM cursor que
// cruza todas as trilhas, marcadores de cena, trilhas, guia de snap e indicador de inserção.
// Arrastar um clipe (mouse ou teclado) envia `move` ao soltar.
import {
  DndContext,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  type Announcements,
  type DragEndEvent,
  type DragMoveEvent,
} from '@dnd-kit/core';
import { useEffect, useRef, useState, type ReactNode } from 'react';

import { t } from '@/lib/i18n';

import { ClipBlock, type ClipThumbs, type TrimEdge } from './ClipBlock';
import { CANVAS_PADDING, MARKER_ROW_HEIGHT, RULER_HEIGHT, TRACK_HEIGHT } from './layout';
import { dropIndex } from './ops';
import { Playhead } from './Playhead';
import { Ruler } from './Ruler';
import { SceneMarkers } from './SceneMarkers';
import { snapTargets } from './snap';
import { frameToPx, pxToFrame } from './timelineMath';
import { TextTrack } from './text/TextTrack';
import { JunctionHandle } from './transitions/JunctionHandle';
import { TransitionBlock } from './transitions/TransitionBlock';
import { totalFrames, type TimelineDoc } from './types';

interface EditorCanvasProps {
  doc: TimelineDoc;
  zoom: number;
  playhead: number;
  selectedId: string | null;
  selectedTextId: string | null;
  waveform: number[] | null;
  /** Miniaturas por `asset_id`; ausente enquanto o servidor ainda gera os proxies. */
  thumbs: Record<string, ClipThumbs | null>;
  /** Junção aberta no seletor (índice do clipe da esquerda), ou `null`. */
  openJunction: number | null;
  onSeek: (frame: number) => void;
  onSeekExact: (frame: number) => void;
  /** Trecho escolhido na régua para o "Renderizar trecho". */
  range: { start: number; end: number } | null;
  onRangeChange: (range: { start: number; end: number }) => void;
  onSelect: (id: string | null) => void;
  onSelectText: (id: string) => void;
  onMove: (id: string, toIndex: number) => void;
  onTrim: (id: string, edge: TrimEdge, deltaFrames: number) => void;
  onMoveText: (id: string, toFrame: number) => void;
  onTrimText: (id: string, edge: TrimEdge, deltaFrames: number) => void;
  onDeleteText: (id: string) => void;
  onOpenJunction: (index: number) => void;
  onZoomWheel: (direction: 'in' | 'out') => void;
}

export function EditorCanvas(props: EditorCanvasProps) {
  const { doc, zoom, playhead, selectedId, selectedTextId, waveform, thumbs, openJunction } = props;
  const { onSeek, onSelect, onMove, onTrim } = props;
  const total = Math.max(totalFrames(doc), 1);
  const width = frameToPx(total, zoom) + CANVAS_PADDING;
  const scrollRef = useRef<HTMLDivElement>(null);
  const originRef = useRef<HTMLDivElement>(null);
  const [guide, setGuide] = useState<number | null>(null);
  const [insertAt, setInsertAt] = useState<number | null>(null);
  const [live, setLive] = useState('');
  const lastTarget = useRef<number | null>(null);
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    // Teclado: M pega o clipe focado, setas movem, Espaço/Enter soltam, Esc cancela.
    useSensor(KeyboardSensor, {
      keyboardCodes: { start: ['KeyM'], cancel: ['Escape'], end: ['Space', 'Enter'] },
    }),
  );

  // Ctrl+roda aproxima/afasta. Precisa de listener não passivo para impedir o zoom da página.
  const wheelRef = useRef(props.onZoomWheel);
  useEffect(() => {
    wheelRef.current = props.onZoomWheel;
  });
  useEffect(() => {
    const element = scrollRef.current;
    if (element === null) return undefined;
    const onWheel = (event: WheelEvent) => {
      if (!event.ctrlKey && !event.metaKey) return;
      event.preventDefault();
      wheelRef.current(event.deltaY < 0 ? 'in' : 'out');
    };
    element.addEventListener('wheel', onWheel, { passive: false });
    return () => {
      element.removeEventListener('wheel', onWheel);
    };
  }, []);

  function targetIndex(id: string, deltaX: number): number | null {
    const clip = doc.clips.find((item) => item.id === id);
    if (clip === undefined) return null;
    const newStart = clip.start_frame + pxToFrame(deltaX, zoom);
    return dropIndex(doc, id, newStart + clip.frame_count / 2);
  }

  /** Quadro da linha de inserção: início do clipe que ficará depois, ou o fim da timeline. */
  function insertionFrame(id: string, target: number): number {
    const others = doc.clips.filter((item) => item.id !== id);
    const after = others[target];
    if (after !== undefined) return after.start_frame;
    const last = others.at(-1);
    return last === undefined ? 0 : last.start_frame + last.frame_count;
  }

  /** Mensagem do arrasto: o `Announcements` do dnd-kit não recebe o deslocamento, então a
   * posição nova é anunciada por esta região `aria-live` (só quando muda). */
  function announce(key: string, id: string, position?: number): string {
    const index = doc.clips.findIndex((item) => item.id === id) + 1;
    return t(key)
      .replace('{clip}', String(index))
      .replace('{position}', String((position ?? 0) + 1));
  }

  function onDragMove(event: DragMoveEvent) {
    const id = String(event.active.id);
    const target = targetIndex(id, event.delta.x);
    setInsertAt(target === null ? null : insertionFrame(id, target));
    if (target !== null && target !== lastTarget.current) {
      lastTarget.current = target;
      setLive(announce('editor.dnd.over', id, target));
    }
  }

  function onDragEnd(event: DragEndEvent) {
    setInsertAt(null);
    lastTarget.current = null;
    const id = String(event.active.id);
    const current = doc.clips.findIndex((item) => item.id === id);
    const target = targetIndex(id, event.delta.x);
    if (target !== null && target !== current) onMove(id, target);
    setLive(announce('editor.dnd.end', id, target ?? current));
  }

  const announcements: Announcements = {
    onDragStart({ active }) {
      lastTarget.current = null;
      return announce('editor.dnd.start', String(active.id));
    },
    onDragOver() {
      return undefined;
    },
    onDragEnd() {
      return undefined; // anunciado em `onDragEnd` acima, que sabe a posição final
    },
    onDragCancel({ active }) {
      lastTarget.current = null;
      return announce('editor.dnd.cancel', String(active.id));
    },
  };

  function clipTargets(id: string): number[] {
    return snapTargets(
      doc.clips.filter((item) => item.id !== id),
      doc.texts,
      [],
    );
  }

  const transitionFor = (index: number) => {
    const from = doc.clips[index];
    const to = doc.clips[index + 1];
    if (from === undefined || to === undefined) return null;
    return (
      doc.transitions.find((item) => item.from_clip === from.id && item.to_clip === to.id) ?? null
    );
  };

  return (
    <div
      ref={scrollRef}
      id="editor-canvas"
      tabIndex={-1}
      className="overflow-x-auto focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded-md border border-border bg-bg"
      data-testid="editor-canvas"
    >
      <div role="status" aria-live="polite" className="sr-only" data-testid="dnd-live">
        {live}
      </div>
      <div ref={originRef} className="relative" style={{ width }}>
        <Ruler
          total={total}
          zoom={zoom}
          fps={doc.fps}
          onSeek={onSeek}
          range={props.range}
          onRangeChange={props.onRangeChange}
        />
        <div style={{ height: MARKER_ROW_HEIGHT }} aria-hidden="true" />
        <SceneMarkers doc={doc} zoom={zoom} onSeek={onSeek} />

        <DndContext
          sensors={sensors}
          accessibility={{
            announcements,
            screenReaderInstructions: { draggable: t('editor.dnd.instructions') },
          }}
          onDragMove={onDragMove}
          onDragEnd={onDragEnd}
          onDragCancel={() => {
            setInsertAt(null);
          }}
        >
          <TrackRow label={t('editor.track.video')}>
            {doc.clips.map((clip, index) => (
              <ClipBlock
                key={clip.id}
                clip={clip}
                index={index}
                fps={doc.fps}
                zoom={zoom}
                selected={clip.id === selectedId}
                thumbs={thumbs[clip.asset_id] ?? null}
                snapTargets={clipTargets(clip.id)}
                onSelect={() => {
                  onSelect(clip.id);
                }}
                onTrim={(edge, delta) => {
                  onTrim(clip.id, edge, delta);
                }}
                onGuide={setGuide}
              />
            ))}
            {doc.transitions.map((item) => {
              const to = doc.clips.find((clip) => clip.id === item.to_clip);
              if (to === undefined) return null;
              return (
                <TransitionBlock
                  key={`${item.from_clip}:${item.to_clip}`}
                  frame={to.start_frame}
                  frames={item.frame_count}
                  fps={doc.fps}
                  zoom={zoom}
                  kind={item.kind}
                />
              );
            })}
            {doc.clips.slice(0, -1).map((clip, index) => {
              const next = doc.clips[index + 1];
              if (next === undefined) return null;
              const current = transitionFor(index);
              return (
                <JunctionHandle
                  key={`${clip.id}:${next.id}`}
                  index={index}
                  frame={next.start_frame}
                  zoom={zoom}
                  kindLabel={current ? t(`editor.transition.${current.kind}`) : null}
                  active={openJunction === index}
                  onOpen={() => {
                    props.onOpenJunction(index);
                  }}
                />
              );
            })}
          </TrackRow>
        </DndContext>

        <TrackRow label={t('editor.track.text')}>
          <TextTrack
            doc={doc}
            zoom={zoom}
            selectedTextId={selectedTextId}
            onSelect={props.onSelectText}
            onMove={props.onMoveText}
            onTrim={props.onTrimText}
            onDelete={props.onDeleteText}
            onGuide={setGuide}
          />
        </TrackRow>

        <TrackRow label={t('editor.track.audio')}>
          <WaveformBars peaks={waveform} width={width} />
        </TrackRow>

        {guide !== null ? (
          <div
            aria-hidden="true"
            data-testid="snap-guide"
            className="pointer-events-none absolute bottom-0 z-10 w-px border-l border-dashed border-warning-fg"
            style={{ left: frameToPx(guide, zoom), top: RULER_HEIGHT }}
          />
        ) : null}
        {insertAt !== null ? (
          <div
            aria-hidden="true"
            data-testid="insert-indicator"
            className="pointer-events-none absolute z-10 w-0.5 bg-accent"
            style={{ left: frameToPx(insertAt, zoom) - 1, top: RULER_HEIGHT, height: TRACK_HEIGHT }}
          />
        ) : null}

        <Playhead
          frame={playhead}
          zoom={zoom}
          total={total}
          fps={doc.fps}
          originRef={originRef}
          onSeek={onSeek}
          onSeekExact={props.onSeekExact}
        />
      </div>
    </div>
  );
}

function TrackRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="relative border-b border-border" style={{ height: TRACK_HEIGHT }}>
      <span className="sr-only">{label}</span>
      {children}
    </div>
  );
}

/** Forma de onda simples: uma barra por pico, distribuída pela largura da trilha. */
export function WaveformBars({ peaks, width }: { peaks: number[] | null; width: number }) {
  if (peaks === null || peaks.length === 0) {
    return <p className="p-2 text-xs text-muted">{t('editor.waveform.pending')}</p>;
  }
  const bar = width / peaks.length;
  return (
    <svg
      role="img"
      aria-label={t('editor.waveform.label')}
      width={width}
      height={TRACK_HEIGHT}
      viewBox={`0 0 ${String(width)} ${String(TRACK_HEIGHT)}`}
      preserveAspectRatio="none"
    >
      {peaks.map((peak, index) => {
        const height = Math.max(1, (peak / 255) * (TRACK_HEIGHT - 8));
        return (
          <rect
            key={index}
            x={index * bar}
            y={(TRACK_HEIGHT - height) / 2}
            width={Math.max(bar - 0.5, 0.5)}
            height={height}
            className="fill-accent"
          />
        );
      })}
    </svg>
  );
}
