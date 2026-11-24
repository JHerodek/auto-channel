// Aba Editor do Estúdio (F3-T15a, passo 5; atalhos de F3-T16b; seek de F3-T15b).
// O servidor é a verdade: cada ação vira uma operação; a tela só mostra o que o servidor devolveu.
import { useEffect, useState } from 'react';

import { EmptyState } from '@/components/EmptyState';
import { t } from '@/lib/i18n';

import { EditorCanvas } from './EditorCanvas';
import { PreviewPlayer } from './PreviewPlayer';
import { AudioPanel } from './audio/AudioPanel';
import { ConflictsBanner } from './ConflictsBanner';
import { RenderRangeButton } from './RenderRangeButton';
import { Inspector, type TransitionKind } from './Inspector';
import { SaveStatus } from './SaveStatus';
import { Toolbar } from './Toolbar';
import {
  addTextOp,
  deleteOp,
  moveOp,
  splitOp,
  splitReason,
  trimOp,
  volumeOp,
  type TimelineOp,
} from './ops';
import { actionFor, isTypingTarget, type EditorAction } from './shortcuts';
import { snapFrame, snapTargets } from './snap';
import { clampZoom } from './timelineMath';
import { useTimeline, useTimelineMedia } from './useTimeline';
import { useWaveform } from './useWaveform';
import { totalFrames, type TextPreset, type TimelineDoc } from './types';

interface EditorTabProps {
  projectId: string;
  productionId: string;
}

const DEFAULT_ZOOM = 2;

export function EditorTab({ projectId, productionId }: EditorTabProps) {
  const timeline = useTimeline(projectId, productionId);
  const media = useTimelineMedia(projectId, productionId);
  const waveform = useWaveform(projectId, media.data?.waveform_asset_id ?? null);
  const [zoom, setZoom] = useState(DEFAULT_ZOOM);
  const [playhead, setPlayhead] = useState(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const doc = timeline.doc;

  const selectedIndex = doc ? doc.clips.findIndex((clip) => clip.id === selectedId) : -1;
  const selected = doc && selectedIndex >= 0 ? doc.clips[selectedIndex] : undefined;
  const next = doc && selectedIndex >= 0 ? doc.clips[selectedIndex + 1] : undefined;

  /** Envia a operação, ou mostra o motivo se o cliente já sabe que ela é inválida. */
  function submitOp(op: TimelineOp | null, reason = t('editor.notice.invalid')) {
    if (op === null) {
      setNotice(reason);
      return;
    }
    setNotice(null);
    timeline.submit(op);
  }

  // Atalhos ligados à janela. Não disparam dentro de campos de texto. Recriado a cada render,
  // assim cada tecla enxerga o documento e a seleção atuais.
  useEffect(() => {
    if (doc === null) return undefined;
    const current: TimelineDoc = doc;
    const onKeyDown = (event: KeyboardEvent) => {
      if (isTypingTarget(event.target)) return;
      const action = actionFor(event);
      if (action === null) return;
      event.preventDefault();
      runAction(action);
    };
    function runAction(action: EditorAction) {
      const index = current.clips.findIndex((clip) => clip.id === selectedId);
      const clip = index >= 0 ? current.clips[index] : undefined;
      switch (action) {
        case 'split': {
          const reason = splitReason(current, playhead);
          submitOp(splitOp(current, playhead), reason ?? undefined);
          return;
        }
        case 'delete':
          if (clip) {
            timeline.submit(deleteOp(clip.id));
            setSelectedId(null);
          }
          return;
        case 'undo':
          timeline.undo();
          return;
        case 'redo':
          timeline.redo();
          return;
        case 'zoomIn':
          setZoom((value) => clampZoom(value * 2));
          return;
        case 'zoomOut':
          setZoom((value) => clampZoom(value / 2));
          return;
        case 'frameBack':
          setPlayhead((value) => Math.max(0, value - 1));
          return;
        case 'frameForward':
          setPlayhead((value) => Math.min(totalFrames(current), value + 1));
          return;
        case 'moveBack':
        case 'moveForward': {
          if (!clip) return;
          const target = index + (action === 'moveBack' ? -1 : 1);
          if (target >= 0 && target < current.clips.length)
            timeline.submit(moveOp(clip.id, target));
          return;
        }
        case 'trimStartIn':
        case 'trimStartOut':
          if (clip) submitOp(trimOp(clip, 'start', action === 'trimStartIn' ? 1 : current.fps));
          return;
        case 'trimEndIn':
        case 'trimEndOut':
          if (clip) submitOp(trimOp(clip, 'end', -(action === 'trimEndIn' ? 1 : current.fps)));
          return;
        case 'playPause':
          setPlaying((value) => !value);
          return;
      }
    }
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
    };
  });

  if (timeline.isError) {
    return (
      <EmptyState
        title={t('editor.noTimeline.title')}
        description={t('editor.noTimeline.description')}
      />
    );
  }
  if (doc === null) {
    return <p className="text-muted">{t('editor.loading')}</p>;
  }

  const total = totalFrames(doc);
  const targets = snapTargets(doc.clips, doc.texts, [playhead]);

  return (
    <section aria-labelledby="editor-title" className="flex flex-col gap-4 p-2">
      <h2 id="editor-title" className="text-lg font-medium">
        {t('editor.title')}
      </h2>

      {media.data?.pending ? (
        <p className="text-sm text-muted">{t('editor.media.pending')}</p>
      ) : null}

      <Toolbar
        splitTitle={splitReason(doc, playhead)}
        canDelete={selected !== undefined}
        canUndo={timeline.canUndo}
        canRedo={timeline.canRedo}
        zoom={zoom}
        onSplit={() => {
          submitOp(splitOp(doc, playhead), splitReason(doc, playhead) ?? undefined);
        }}
        onDelete={() => {
          if (selected) {
            timeline.submit(deleteOp(selected.id));
            setSelectedId(null);
          }
        }}
        onUndo={timeline.undo}
        onRedo={timeline.redo}
        onZoomIn={() => {
          setZoom((value) => clampZoom(value * 2));
        }}
        onZoomOut={() => {
          setZoom((value) => clampZoom(value / 2));
        }}
        onAddText={(text: string, preset: TextPreset) => {
          submitOp(addTextOp(playhead, doc.fps, text, preset));
        }}
      />

      <div className="flex flex-wrap items-center justify-between gap-2">
        <SaveStatus
          version={timeline.version}
          saving={timeline.isSaving}
          error={timeline.errorMessage}
        />
        <p className="text-xs text-muted">{t('editor.hint.shortcuts')}</p>
      </div>
      {notice !== null ? (
        <p role="alert" className="text-sm text-danger-fg">
          {notice}
        </p>
      ) : null}

      <PreviewPlayer
        projectId={projectId}
        doc={doc}
        proxyByAsset={proxyMap(media.data?.clips ?? [])}
        playhead={playhead}
        playing={playing}
        onAdvance={(frames) => {
          setPlayhead((value) => Math.min(total, value + frames));
        }}
        onEnd={() => {
          setPlaying(false);
        }}
      />

      <EditorCanvas
        doc={doc}
        zoom={zoom}
        playhead={playhead}
        selectedId={selectedId}
        waveform={waveform.data ?? null}
        onSeek={(frame) => {
          setPlayhead(Math.min(total, Math.max(0, snapFrame(frame, targets, zoom).frame)));
        }}
        onSelect={setSelectedId}
        onMove={(id, toIndex) => {
          timeline.submit(moveOp(id, toIndex));
        }}
        onMoveText={(id, toFrame) => {
          timeline.submit({ op: 'move', clip: id, to_frame: toFrame });
        }}
        onTrim={(id, edge, delta) => {
          const clip = doc.clips.find((item) => item.id === id);
          if (clip) submitOp(trimOp(clip, edge, delta));
        }}
      />

      <ConflictsBanner
        conflicts={doc.conflicts}
        onDismiss={timeline.dismissConflicts}
        onApply={timeline.applyConflict}
        onGoTo={(clipId) => {
          const clip = doc.clips.find((item) => item.id === clipId);
          if (clip) {
            setSelectedId(clip.id);
            setPlayhead(clip.start_frame);
          }
        }}
      />

      <RenderRangeButton
        projectId={projectId}
        productionId={productionId}
        playhead={playhead}
        totalFrames={total}
        fps={doc.fps}
      />

      <AudioPanel
        audio={doc.audio}
        fps={doc.fps}
        onChange={(patch) => {
          timeline.submit({ op: 'set_audio', ...patch });
        }}
      />

      <Inspector
        clip={selected ?? null}
        index={selectedIndex}
        fps={doc.fps}
        hasNext={next !== undefined}
        onVolume={(volume) => {
          if (selected) submitOp(volumeOp(selected.id, volume));
        }}
        onTransition={(kind: TransitionKind, frames: number) => {
          if (selected && next) {
            timeline.submit({
              op: 'set_transition',
              from_clip: selected.id,
              to_clip: next.id,
              kind,
              frame_count: frames,
            });
          }
        }}
      />
    </section>
  );
}

/** asset_id do clipe → asset_id do proxy 360p (ou `null` enquanto não existe). */
function proxyMap(
  clips: { asset_id: string; proxy_asset_id?: string | null }[],
): Record<string, string | null> {
  return Object.fromEntries(clips.map((clip) => [clip.asset_id, clip.proxy_asset_id ?? null]));
}
