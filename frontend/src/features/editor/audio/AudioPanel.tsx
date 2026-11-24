// Painel de áudio do mestre (F3-T19, passo 4): volume da trilha, ducking e fades. Cada mudança
// vira `set_audio`. A prévia no navegador é aproximada: o ducking só é fiel no render (T21).
import { DEFAULT_AUDIO, type TimelineAudio } from '../types';

import { t } from '@/lib/i18n';

interface AudioPanelProps {
  audio: TimelineAudio;
  fps: number;
  onChange: (patch: Partial<TimelineAudio>) => void;
}

export function AudioPanel({ audio, fps, onChange }: AudioPanelProps) {
  const fadeInS = (audio.fade_in_frames / fps).toFixed(1).replace('.', ',');
  const fadeOutS = (audio.fade_out_frames / fps).toFixed(1).replace('.', ',');
  const isDefaultDucking =
    audio.duck_threshold === DEFAULT_AUDIO.duck_threshold &&
    audio.duck_ratio === DEFAULT_AUDIO.duck_ratio;

  return (
    <fieldset className="flex flex-col gap-4 rounded-md border border-border p-3 text-sm">
      <legend className="px-1 font-medium">{t('editor.audio.title')}</legend>

      <label className="flex flex-col gap-1">
        {t('editor.audio.musicVolume')}:{' '}
        <span data-testid="music-volume-value">{Math.round(audio.music_volume * 100)}%</span>
        <input
          type="range"
          min={0}
          max={1}
          step={0.01}
          value={audio.music_volume}
          onChange={(event) => {
            onChange({ music_volume: Number(event.target.value) });
          }}
        />
      </label>

      <div className="flex flex-col gap-2">
        <div className="flex items-center justify-between">
          <span className="font-medium">{t('editor.audio.ducking')}</span>
          <button
            type="button"
            disabled={isDefaultDucking}
            className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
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
        <label className="flex flex-col gap-1">
          {t('editor.audio.duckThreshold')}
          <input
            type="range"
            min={0.01}
            max={0.5}
            step={0.01}
            value={audio.duck_threshold}
            onChange={(event) => {
              onChange({ duck_threshold: Number(event.target.value) });
            }}
          />
        </label>
        <label className="flex flex-col gap-1">
          {t('editor.audio.duckRatio')}
          <input
            type="range"
            min={1}
            max={20}
            step={0.5}
            value={audio.duck_ratio}
            onChange={(event) => {
              onChange({ duck_ratio: Number(event.target.value) });
            }}
          />
        </label>
        <p className="text-xs text-muted">{t('editor.audio.duckPreviewNote')}</p>
      </div>

      <div className="flex flex-wrap gap-4">
        <label className="flex flex-col gap-1">
          {t('editor.audio.fadeIn')} ({fadeInS} s)
          <input
            type="number"
            min={0}
            max={20}
            step={0.5}
            value={Number((audio.fade_in_frames / fps).toFixed(2))}
            onChange={(event) => {
              onChange({ fade_in_frames: Math.round(Number(event.target.value) * fps) });
            }}
            className="w-24 rounded-md border border-border bg-bg px-2 py-1 text-text"
          />
        </label>
        <label className="flex flex-col gap-1">
          {t('editor.audio.fadeOut')} ({fadeOutS} s)
          <input
            type="number"
            min={0}
            max={20}
            step={0.5}
            value={Number((audio.fade_out_frames / fps).toFixed(2))}
            onChange={(event) => {
              onChange({ fade_out_frames: Math.round(Number(event.target.value) * fps) });
            }}
            className="w-24 rounded-md border border-border bg-bg px-2 py-1 text-text"
          />
        </label>
      </div>
    </fieldset>
  );
}
