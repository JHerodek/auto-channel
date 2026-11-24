// Palco da timeline (F3-T15a, passos 2-3; F3-T15b, passos 2 e 4): régua com seek, cursor
// sincronizado, trilhas e marcadores de cena. Arrastar um clipe envia `move` ao soltar.
import { DndContext, PointerSensor, useSensor, useSensors, type DragEndEvent } from '@dnd-kit/core';
import type { PointerEvent, ReactNode } from 'react';

import { t } from '@/lib/i18n';

import { ClipBlock, type TrimEdge } from './ClipBlock';
import { TextBlock } from './TextBlock';
import { dropIndex } from './ops';
import { frameToPx, pxToFrame, rulerTicks, timecode } from './timelineMath';
import { totalFrames, type TimelineDoc } from './types';

const RULER_HEIGHT = 24;
const TRACK_HEIGHT = 56;

interface EditorCanvasProps {
  doc: TimelineDoc;
  zoom: number;
  playhead: number;
  selectedId: string | null;
  waveform: number[] | null;
  onSeek: (frame: number) => void;
  onSelect: (id: string | null) => void;
  onMove: (id: string, toIndex: number) => void;
  onTrim: (id: string, edge: TrimEdge, deltaFrames: number) => void;
  onMoveText: (id: string, toFrame: number) => void;
}

export function EditorCanvas(props: EditorCanvasProps) {
  const {
    doc,
    zoom,
    playhead,
    selectedId,
    waveform,
    onSeek,
    onSelect,
    onMove,
    onTrim,
    onMoveText,
  } = props;
  const total = Math.max(totalFrames(doc), 1);
  const width = frameToPx(total, zoom) + 64;
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 4 } }));

  function onDragEnd(event: DragEndEvent) {
    const id = String(event.active.id);
    const clip = doc.clips.find((item) => item.id === id);
    if (clip === undefined) return;
    const current = doc.clips.findIndex((item) => item.id === id);
    const newStart = clip.start_frame + pxToFrame(event.delta.x, zoom);
    const target = dropIndex(doc, id, newStart + clip.frame_count / 2);
    if (target !== current) onMove(id, target);
  }

  return (
    <div
      className="overflow-x-auto rounded-md border border-border bg-bg"
      data-testid="editor-canvas"
    >
      <div className="relative" style={{ width }}>
        <Ruler total={total} zoom={zoom} fps={doc.fps} onSeek={onSeek} />
        <div className="relative" style={{ height: TRACK_HEIGHT }}>
          <Playhead frame={playhead} zoom={zoom} total={total} fps={doc.fps} />
        </div>

        <DndContext sensors={sensors} onDragEnd={onDragEnd}>
          <TrackRow label={t('editor.track.video')}>
            {doc.clips.map((clip, index) => (
              <ClipBlock
                key={clip.id}
                clip={clip}
                index={index}
                fps={doc.fps}
                zoom={zoom}
                selected={clip.id === selectedId}
                onSelect={() => {
                  onSelect(clip.id);
                }}
                onTrim={(edge, delta) => {
                  onTrim(clip.id, edge, delta);
                }}
              />
            ))}
          </TrackRow>
        </DndContext>

        <TrackRow label={t('editor.track.text')}>
          {doc.texts.map((text) => (
            <TextBlock
              key={text.id}
              text={text}
              fps={doc.fps}
              zoom={zoom}
              onMove={(toFrame) => {
                onMoveText(text.id, toFrame);
              }}
              onTrim={(edge, delta) => {
                onTrim(text.id, edge, delta);
              }}
            />
          ))}
        </TrackRow>

        <TrackRow label={t('editor.track.audio')}>
          <WaveformBars peaks={waveform} width={width} />
        </TrackRow>

        <SceneMarkers doc={doc} zoom={zoom} />
      </div>
    </div>
  );
}

function Ruler({
  total,
  zoom,
  fps,
  onSeek,
}: {
  total: number;
  zoom: number;
  fps: number;
  onSeek: (frame: number) => void;
}) {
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
      className="relative cursor-pointer select-none border-b border-border text-xs text-muted"
      style={{ height: RULER_HEIGHT }}
    >
      {rulerTicks(total, zoom, fps).map((tick) => (
        <span
          key={tick.frame}
          className="absolute top-0 pl-1"
          style={{ left: frameToPx(tick.frame, zoom) }}
        >
          {tick.label}
        </span>
      ))}
    </div>
  );
}

function Playhead({
  frame,
  zoom,
  total,
  fps,
}: {
  frame: number;
  zoom: number;
  total: number;
  fps: number;
}) {
  return (
    <div
      role="slider"
      tabIndex={0}
      aria-label={t('editor.playhead')}
      aria-valuemin={0}
      aria-valuemax={total}
      aria-valuenow={frame}
      aria-valuetext={timecode(frame, fps)}
      data-testid="playhead"
      className="pointer-events-none absolute -top-6 bottom-0 w-px bg-accent"
      style={{ left: frameToPx(frame, zoom) }}
    />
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

function SceneMarkers({ doc, zoom }: { doc: TimelineDoc; zoom: number }) {
  return (
    <div aria-hidden="true">
      {doc.clips.map((clip, index) => (
        <span
          key={clip.id}
          data-testid="scene-marker"
          className="pointer-events-none absolute -top-6 text-[10px] text-muted"
          style={{ left: frameToPx(clip.start_frame, zoom) + 2 }}
        >
          {String(index + 1)}
        </span>
      ))}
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
