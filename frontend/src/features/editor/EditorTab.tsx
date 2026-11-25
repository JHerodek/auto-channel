// Aba Editor do Estúdio (F3-T15a, passo 5; atalhos de F3-T16b; seek de F3-T15b).
// O servidor é a verdade: cada ação vira uma operação; a tela só mostra o que o servidor devolveu.
import { useMemo, useState } from 'react';

import { ConfirmDialog } from '@/components/ConfirmDialog';
import { EmptyState } from '@/components/EmptyState';
import { Skeleton } from '@/components/Skeleton';
import { useKeyHandler } from '@/hooks/useHotkey';
import { JobProgress } from '@/features/queue/JobProgress';
import { t } from '@/lib/i18n';

import { EditorCanvas } from './EditorCanvas';
import { PreviewPlayer } from './PreviewPlayer';
import { AudioPanel } from './audio/AudioPanel';
import { ConflictsBanner } from './ConflictsBanner';
import { RenderEditedButton } from './RenderEditedButton';
import { RenderRangeButton } from './RenderRangeButton';
import { Inspector } from './Inspector';
import { SaveStatus } from './SaveStatus';
import { Toolbar } from './Toolbar';
import type { ClipThumbs } from './ClipBlock';
import { AddText } from './text/AddText';
import { TextInspector } from './text/TextInspector';
import { TransitionPicker } from './transitions/TransitionPicker';
import {
  addTextOp,
  clipAttachments,
  clipTrimReason,
  deleteOp,
  editTextOps,
  moveOp,
  moveTextOp,
  splitOp,
  splitReason,
  textTrimReason,
  trimOp,
  volumeOp,
  type TimelineOp,
} from './ops';
import { actionFor, isActivatableTarget, type EditorAction } from './shortcuts';
import { snapFrame, snapTargets } from './snap';
import { parseSprite } from './thumbnails';
import { clampZoom } from './timelineMath';
import { useTimeline, useTimelineMedia, useTimelineVersions } from './useTimeline';
import { useWaveform } from './useWaveform';
import { totalFrames } from './types';

interface EditorTabProps {
  projectId: string;
  productionId: string;
}

const DEFAULT_ZOOM = 2;

export function EditorTab({ projectId, productionId }: EditorTabProps) {
  const timeline = useTimeline(projectId, productionId);
  const media = useTimelineMedia(projectId, productionId);
  const versions = useTimelineVersions(projectId, productionId);
  const waveform = useWaveform(projectId, media.data?.waveform_asset_id ?? null);
  const [zoom, setZoom] = useState(DEFAULT_ZOOM);
  const [playhead, setPlayhead] = useState(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedTextId, setSelectedTextId] = useState<string | null>(null);
  const [openJunction, setOpenJunction] = useState<number | null>(null);
  const [pendingDelete, setPendingDelete] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const [range, setRange] = useState<{ start: number; end: number } | null>(null);
  const doc = timeline.doc;

  const mediaClips = media.data?.clips;
  const proxyByAsset = useMemo(
    () =>
      Object.fromEntries((mediaClips ?? []).map((clip) => [clip.asset_id, clip.proxy_asset_id])),
    [mediaClips],
  );
  const thumbs = useMemo(() => {
    const result: Record<string, ClipThumbs | null> = {};
    for (const clip of mediaClips ?? []) {
      const sprite = parseSprite(clip.sprite);
      result[clip.asset_id] =
        clip.sprite_asset_id && sprite
          ? { src: `/api/v1/projects/${projectId}/assets/${clip.sprite_asset_id}/content`, sprite }
          : null;
    }
    return result;
  }, [mediaClips, projectId]);

  const selectedIndex = doc ? doc.clips.findIndex((clip) => clip.id === selectedId) : -1;
  const selected = doc && selectedIndex >= 0 ? doc.clips[selectedIndex] : undefined;
  const selectedText = doc ? doc.texts.find((text) => text.id === selectedTextId) : undefined;
  const total = doc ? totalFrames(doc) : 0;

  /** Envia a operação, ou mostra o motivo se o cliente já sabe que ela é inválida. */
  function submitOp(op: TimelineOp | null, reason = t('editor.notice.invalid')) {
    if (op === null) {
      setNotice(reason);
      return;
    }
    setNotice(null);
    void timeline.submit(op);
  }

  function seek(frame: number) {
    if (doc === null) return;
    // O cursor gruda nas bordas de clipes e textos (nunca em si mesmo).
    const targets = snapTargets(doc.clips, doc.texts, []);
    setPlayhead(Math.min(total, Math.max(0, snapFrame(frame, targets, zoom).frame)));
  }

  function zoomBy(direction: 'in' | 'out') {
    setZoom((value) => clampZoom(direction === 'in' ? value * 2 : value / 2));
  }

  function requestDeleteClip(clipId: string) {
    if (doc === null) return;
    const clip = doc.clips.find((item) => item.id === clipId);
    if (clip === undefined) return;
    const attached = clipAttachments(doc, clip);
    if (attached.texts > 0 || attached.transitions > 0) {
      setPendingDelete(clip.id);
      return;
    }
    submitOp(deleteOp(clip.id));
    setSelectedId(null);
  }

  function deleteSelection() {
    if (selectedText) {
      submitOp(deleteOp(selectedText.id));
      setSelectedTextId(null);
    } else if (selected) {
      requestDeleteClip(selected.id);
    }
  }

  function togglePlay(next: boolean) {
    // Tocar do fim recomeça do início.
    if (next && playhead >= total) setPlayhead(0);
    setPlaying(next);
  }

  function runAction(action: EditorAction) {
    if (doc === null) return;
    switch (action) {
      case 'split':
        submitOp(splitOp(doc, playhead), splitReason(doc, playhead) ?? undefined);
        return;
      case 'delete':
        deleteSelection();
        return;
      case 'undo':
        timeline.undo();
        return;
      case 'redo':
        timeline.redo();
        return;
      case 'zoomIn':
        zoomBy('in');
        return;
      case 'zoomOut':
        zoomBy('out');
        return;
      case 'frameBack':
        setPlayhead((value) => Math.max(0, value - 1));
        return;
      case 'frameForward':
        setPlayhead((value) => Math.min(total, value + 1));
        return;
      case 'secondBack':
        setPlayhead((value) => Math.max(0, value - doc.fps));
        return;
      case 'secondForward':
        setPlayhead((value) => Math.min(total, value + doc.fps));
        return;
      case 'moveBack':
      case 'moveForward': {
        if (!selected) return;
        const target = selectedIndex + (action === 'moveBack' ? -1 : 1);
        if (target >= 0 && target < doc.clips.length) submitOp(moveOp(selected.id, target));
        return;
      }
      case 'trimStartIn':
      case 'trimStartOut':
        if (selected) trimClip(selected.id, 'start', action === 'trimStartIn' ? 1 : doc.fps);
        return;
      case 'trimEndIn':
      case 'trimEndOut':
        if (selected) trimClip(selected.id, 'end', -(action === 'trimEndIn' ? 1 : doc.fps));
        return;
      case 'playPause':
        togglePlay(!playing);
        return;
      case 'play':
        togglePlay(true);
        return;
      case 'pause':
        setPlaying(false);
        return;
    }
  }

  function trimClip(id: string, edge: 'start' | 'end', delta: number) {
    const clip = doc?.clips.find((item) => item.id === id);
    if (clip === undefined) return;
    const reason = clipTrimReason(clip, edge, delta);
    submitOp(reason === null ? trimOp(clip, edge, delta) : null, reason ?? undefined);
  }

  function trimText(id: string, edge: 'start' | 'end', delta: number) {
    const text = doc?.texts.find((item) => item.id === id);
    if (text === undefined) return;
    const reason = textTrimReason(text, edge, delta);
    submitOp(reason === null ? trimOp(text, edge, delta) : null, reason ?? undefined);
  }

  // Atalhos na janela (mesma guarda de campos e diálogos do `useHotkey`). Espaço não é tomado de
  // botões (que já o usam para ativar) e teclas repetidas são ignoradas por `actionFor`.
  useKeyHandler((event) => {
    if (doc === null) return false;
    const action = actionFor(event);
    if (action === null) return false;
    if (action === 'playPause' && isActivatableTarget(event.target)) return false;
    runAction(action);
    return true;
  });

  if (timeline.isLoading) {
    return <Skeleton rows={4} label={t('editor.loading')} />;
  }
  if (timeline.isError || doc === null) {
    return (
      <EmptyState
        title={t('editor.noTimeline.title')}
        description={timeline.loadError ?? t('editor.noTimeline.description')}
        action={{ label: t('editor.error.retry'), onClick: timeline.refetch }}
      />
    );
  }

  const junctionFrom = openJunction === null ? undefined : doc.clips[openJunction];
  const junctionTo = openJunction === null ? undefined : doc.clips[openJunction + 1];
  const pending = pendingDelete ? doc.clips.find((clip) => clip.id === pendingDelete) : undefined;
  const pendingAttached = pending ? clipAttachments(doc, pending) : null;
  const pendingNumber = pending ? doc.clips.indexOf(pending) + 1 : 0;
  const proxyTotal = mediaClips?.length ?? 0;
  const proxyReady = mediaClips?.filter((clip) => clip.proxy_asset_id).length ?? 0;

  return (
    <section aria-labelledby="editor-title" className="flex flex-col gap-4 p-2">
      <h2 id="editor-title" className="text-lg font-medium">
        {t('editor.title')}
      </h2>

      {media.data?.pending ? (
        <JobProgress
          value={proxyTotal > 0 ? proxyReady / proxyTotal : null}
          message={t('editor.media.pending')}
        />
      ) : null}

      <Toolbar
        splitTitle={splitReason(doc, playhead)}
        canDelete={selected !== undefined || selectedText !== undefined}
        canUndo={timeline.canUndo}
        canRedo={timeline.canRedo}
        playing={playing}
        zoom={zoom}
        onTogglePlay={() => {
          togglePlay(!playing);
        }}
        onSplit={() => {
          submitOp(splitOp(doc, playhead), splitReason(doc, playhead) ?? undefined);
        }}
        onDelete={deleteSelection}
        onUndo={timeline.undo}
        onRedo={timeline.redo}
        onZoomIn={() => {
          zoomBy('in');
        }}
        onZoomOut={() => {
          zoomBy('out');
        }}
      />

      <AddText
        onAdd={(text, preset) => {
          submitOp(addTextOp(playhead, doc.fps, text, preset));
        }}
      />

      <div className="flex flex-wrap items-center justify-between gap-2">
        <SaveStatus
          version={timeline.version}
          saving={timeline.isSaving}
          error={timeline.errorMessage}
          versions={versions.data}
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
        proxyByAsset={proxyByAsset}
        playhead={playhead}
        playing={playing}
        onFrame={(frame) => {
          setPlayhead(Math.min(total, Math.max(0, frame)));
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
        selectedTextId={selectedTextId}
        waveform={waveform.data ?? null}
        thumbs={thumbs}
        openJunction={openJunction}
        onSeek={seek}
        range={range}
        onRangeChange={setRange}
        onSeekExact={(frame) => {
          setPlayhead(Math.min(total, Math.max(0, frame)));
        }}
        onSelect={(id) => {
          setSelectedId(id);
          setSelectedTextId(null);
        }}
        onSelectText={(id) => {
          setSelectedTextId(id);
          setSelectedId(null);
        }}
        onMove={(id, toIndex) => {
          submitOp(moveOp(id, toIndex));
        }}
        onTrim={trimClip}
        onMoveText={(id, toFrame) => {
          submitOp(moveTextOp(id, toFrame));
        }}
        onTrimText={trimText}
        onDeleteText={(id) => {
          submitOp(deleteOp(id));
          setSelectedTextId(null);
        }}
        onOpenJunction={(index) => {
          setOpenJunction((current) => (current === index ? null : index));
        }}
        onZoomWheel={zoomBy}
      />

      {junctionFrom && junctionTo && openJunction !== null ? (
        <TransitionPicker
          from={junctionFrom}
          to={junctionTo}
          fromIndex={openJunction}
          fps={doc.fps}
          current={
            doc.transitions.find(
              (item) => item.from_clip === junctionFrom.id && item.to_clip === junctionTo.id,
            ) ?? null
          }
          onApply={(kind, frames) => {
            submitOp({
              op: 'set_transition',
              from_clip: junctionFrom.id,
              to_clip: junctionTo.id,
              kind,
              frame_count: frames,
            });
            setOpenJunction(null);
          }}
          onClose={() => {
            setOpenJunction(null);
          }}
        />
      ) : null}

      {selectedText ? (
        <TextInspector
          text={selectedText}
          fps={doc.fps}
          onApply={(changes) => {
            const ops = editTextOps(selectedText, changes);
            if (ops === null) {
              setNotice(t('editor.notice.invalid'));
              return;
            }
            setNotice(null);
            setSelectedTextId(null);
            void timeline.submitAll(ops);
          }}
          onDelete={() => {
            submitOp(deleteOp(selectedText.id));
            setSelectedTextId(null);
          }}
        />
      ) : null}

      <ConflictsBanner
        conflicts={doc.conflicts}
        onDismiss={timeline.dismissConflicts}
        onDismissFocus={() => {
          document.getElementById('editor-canvas')?.focus();
        }}
        onApply={timeline.applyConflict}
        onGoTo={(clipId) => {
          const clip = doc.clips.find((item) => item.id === clipId);
          if (clip) {
            setSelectedId(clip.id);
            setPlayhead(clip.start_frame);
          }
        }}
      />

      <RenderEditedButton
        projectId={projectId}
        productionId={productionId}
        baseVersion={timeline.version}
      />

      <RenderRangeButton
        projectId={projectId}
        productionId={productionId}
        playhead={playhead}
        totalFrames={total}
        fps={doc.fps}
        range={range}
      />

      <AudioPanel
        audio={doc.audio}
        fps={doc.fps}
        onChange={(patch) => {
          submitOp({ op: 'set_audio', ...patch });
        }}
      />

      <Inspector
        clip={selected ?? null}
        index={selectedIndex}
        fps={doc.fps}
        onVolume={(volume) => {
          if (selected) submitOp(volumeOp(selected.id, volume));
        }}
      />

      <ConfirmDialog
        open={pending !== undefined}
        danger
        title={t('editor.delete.title').replace('{clip}', String(pendingNumber))}
        description={
          <>
            <p>
              {t('editor.delete.attached')
                .replace('{texts}', String(pendingAttached?.texts ?? 0))
                .replace('{transitions}', String(pendingAttached?.transitions ?? 0))}
            </p>
            <p className="mt-2">{t('editor.delete.note')}</p>
          </>
        }
        confirmLabel={t('editor.action.delete')}
        onConfirm={() => {
          if (pending) {
            submitOp(deleteOp(pending.id));
            setSelectedId(null);
          }
          setPendingDelete(null);
        }}
        onCancel={() => {
          setPendingDelete(null);
        }}
      />
    </section>
  );
}
