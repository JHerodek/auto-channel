// Painel do clipe selecionado (F3-T15a passo 4; F3-T18 passo 1 para transições com presets).
import { useState } from 'react';

import { t } from '@/lib/i18n';

import { secondsLabel } from './timelineMath';
import type { TimelineClip } from './types';

export const TRANSITION_KINDS = [
  'none',
  'fade',
  'fadeblack',
  'dissolve',
  'wipeleft',
  'slideleft',
] as const;
export type TransitionKind = (typeof TRANSITION_KINDS)[number];

interface InspectorProps {
  clip: TimelineClip | null;
  index: number;
  fps: number;
  hasNext: boolean;
  onVolume: (volume: number) => void;
  onTransition: (kind: TransitionKind, frames: number) => void;
}

export function Inspector({ clip, index, fps, hasNext, onVolume, onTransition }: InspectorProps) {
  // a chave por clipe reinicia os campos quando a seleção muda (evita volume obsoleto)
  return (
    <InspectorBody
      key={clip?.id ?? 'none'}
      clip={clip}
      index={index}
      fps={fps}
      hasNext={hasNext}
      onVolume={onVolume}
      onTransition={onTransition}
    />
  );
}

function InspectorBody({ clip, index, fps, hasNext, onVolume, onTransition }: InspectorProps) {
  const [volume, setVolume] = useState<string>(clip ? String(clip.volume) : '1');
  const [kind, setKind] = useState<TransitionKind>('fade');
  const [frames, setFrames] = useState<string>(String(Math.round(fps / 2)));

  if (clip === null) {
    return <p className="text-sm text-muted">{t('editor.inspector.empty')}</p>;
  }

  function commitVolume() {
    const value = Number(volume.replace(',', '.'));
    if (!Number.isFinite(value) || value < 0 || value > 2) return;
    if (value !== clip?.volume) onVolume(value);
  }

  return (
    <div className="flex flex-col gap-3 text-sm">
      <h3 className="font-medium">
        {t('editor.clip.label')} {index + 1}
      </h3>
      <p className="text-muted">
        {t('editor.inspector.duration')}: {secondsLabel(clip.frame_count, fps)}
      </p>
      <label className="flex flex-col gap-1">
        {t('editor.inspector.volume')}
        <input
          type="number"
          min={0}
          max={2}
          step={0.1}
          value={volume}
          onChange={(event) => {
            setVolume(event.target.value);
          }}
          onBlur={commitVolume}
          onKeyDown={(event) => {
            if (event.key === 'Enter') commitVolume();
          }}
          className="w-24 rounded-md border border-border bg-bg px-2 py-1 text-text"
        />
      </label>

      {hasNext ? (
        <fieldset className="flex flex-col gap-2 rounded-md border border-border p-2">
          <legend className="px-1">{t('editor.inspector.transition')}</legend>
          <label className="flex flex-col gap-1">
            {t('editor.inspector.transitionKind')}
            <select
              value={kind}
              onChange={(event) => {
                setKind(event.target.value as TransitionKind);
              }}
              className="rounded-md border border-border bg-bg px-2 py-1 text-text"
            >
              {TRANSITION_KINDS.map((item) => (
                <option key={item} value={item}>
                  {t(`editor.transition.${item}`)}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1">
            {t('editor.inspector.transitionFrames')}
            <input
              type="number"
              min={1}
              step={1}
              value={frames}
              onChange={(event) => {
                setFrames(event.target.value);
              }}
              className="w-24 rounded-md border border-border bg-bg px-2 py-1 text-text"
            />
          </label>
          <button
            type="button"
            className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
            onClick={() => {
              const count = Math.round(Number(frames));
              if (Number.isInteger(count) && count > 0) onTransition(kind, count);
            }}
          >
            {t('editor.inspector.applyTransition')}
          </button>
        </fieldset>
      ) : null}
    </div>
  );
}
