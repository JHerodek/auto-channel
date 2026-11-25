// Painel de áudio do mestre (F3-T19, passo 4): volume da trilha, ducking e fades. Cada mudança
// vira UM `set_audio`, enviado ao soltar o controle (não a cada movimento do slider). A prévia
// no navegador é aproximada: o ducking só é fiel no render (T21).
import { useState } from 'react';

import { t } from '@/lib/i18n';

import { DEFAULT_AUDIO, type TimelineAudio } from '../types';

interface AudioPanelProps {
  audio: TimelineAudio;
  fps: number;
  onChange: (patch: Partial<TimelineAudio>) => void;
}

const FOCUS = 'focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none';

function decimal(value: number, digits = 2): string {
  return value.toFixed(digits).replace('.', ',');
}

export function AudioPanel({ audio, fps, onChange }: AudioPanelProps) {
  const isDefaultDucking =
    audio.duck_threshold === DEFAULT_AUDIO.duck_threshold &&
    audio.duck_ratio === DEFAULT_AUDIO.duck_ratio;

  return (
    <fieldset className="flex flex-col gap-4 rounded-md border border-border p-3 text-sm">
      <legend className="px-1 font-medium">{t('editor.audio.title')}</legend>

      <ReleaseRange
        label={t('editor.audio.musicVolume')}
        value={audio.music_volume}
        min={0}
        max={1}
        step={0.01}
        valueText={(value) => `${String(Math.round(value * 100))}%`}
        valueTestId="music-volume-value"
        onCommit={(value) => {
          onChange({ music_volume: value });
        }}
      />

      <div className="flex flex-col gap-2">
        <div className="flex items-center justify-between">
          <span className="font-medium">{t('editor.audio.ducking')}</span>
          <button
            type="button"
            disabled={isDefaultDucking}
            className={`rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50 ${FOCUS}`}
            onClick={() => {
              onChange({
                duck_threshold: DEFAULT_AUDIO.duck_threshold,
                duck_ratio: DEFAULT_AUDIO.duck_ratio,
              });
            }}
          >
            {t('editor.audio.default')}
          </button>
        </div>
        <ReleaseRange
          label={t('editor.audio.duckThreshold')}
          value={audio.duck_threshold}
          min={0.01}
          max={0.5}
          step={0.01}
          valueText={(value) => decimal(value)}
          valueTestId="duck-threshold-value"
          onCommit={(value) => {
            onChange({ duck_threshold: value });
          }}
        />
        <ReleaseRange
          label={t('editor.audio.duckRatio')}
          value={audio.duck_ratio}
          min={1}
          max={20}
          step={0.5}
          valueText={(value) => `${decimal(value, 1)}:1`}
          valueTestId="duck-ratio-value"
          onCommit={(value) => {
            onChange({ duck_ratio: value });
          }}
        />
        <p className="text-xs text-muted">{t('editor.audio.duckPreviewNote')}</p>
      </div>

      <div className="flex flex-wrap gap-4">
        <SecondsField
          label={t('editor.audio.fadeIn')}
          frames={audio.fade_in_frames}
          fps={fps}
          onCommit={(frames) => {
            onChange({ fade_in_frames: frames });
          }}
        />
        <SecondsField
          label={t('editor.audio.fadeOut')}
          frames={audio.fade_out_frames}
          fps={fps}
          onCommit={(frames) => {
            onChange({ fade_out_frames: frames });
          }}
        />
      </div>
    </fieldset>
  );
}

interface ReleaseRangeProps {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  valueText: (value: number) => string;
  valueTestId: string;
  onCommit: (value: number) => void;
}

/** Slider que mostra o valor em texto enquanto move e só envia ao soltar (mouse, toque ou teclado). */
function ReleaseRange(props: ReleaseRangeProps) {
  const { label, value, min, max, step, valueText, valueTestId, onCommit } = props;
  const [draft, setDraft] = useState<number | null>(null);
  const shown = draft ?? value;

  function commit() {
    if (draft !== null && draft !== value) onCommit(draft);
    setDraft(null);
  }

  return (
    <label className="flex flex-col gap-1">
      <span>
        {label}: <span data-testid={valueTestId}>{valueText(shown)}</span>
      </span>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={shown}
        aria-valuetext={valueText(shown)}
        onChange={(event) => {
          setDraft(Number(event.target.value));
        }}
        onPointerUp={commit}
        onKeyUp={commit}
        onBlur={commit}
        className={FOCUS}
      />
    </label>
  );
}

interface SecondsFieldProps {
  label: string;
  frames: number;
  fps: number;
  onCommit: (frames: number) => void;
}

/** Campo em segundos que envia ao sair do campo ou com Enter, em quadros inteiros. */
function SecondsField({ label, frames, fps, onCommit }: SecondsFieldProps) {
  const seconds = Number((frames / fps).toFixed(2));
  const [draft, setDraft] = useState<string | null>(null);

  function commit() {
    if (draft === null) return;
    setDraft(null);
    const next = Math.round(Number(draft.replace(',', '.')) * fps);
    if (Number.isFinite(next) && next >= 0 && next !== frames) onCommit(next);
  }

  return (
    <label className="flex flex-col gap-1">
      {label} ({decimal(frames / fps, 1)} s)
      <input
        type="number"
        min={0}
        max={20}
        step={0.5}
        value={draft ?? seconds}
        onChange={(event) => {
          setDraft(event.target.value);
        }}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === 'Enter') commit();
        }}
        className={`w-24 rounded-md border border-border bg-bg px-2 py-1 text-text ${FOCUS}`}
      />
    </label>
  );
}
