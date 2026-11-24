// Painel do clipe selecionado (F3-T15a passo 4): duração (somente leitura) e volume
// (`set_volume`). A transição é escolhida na junção (`transitions/TransitionPicker.tsx`).
import { useState } from 'react';

import { t } from '@/lib/i18n';

import { secondsLabel } from './timelineMath';
import type { TimelineClip } from './types';

interface InspectorProps {
  clip: TimelineClip | null;
  index: number;
  fps: number;
  onVolume: (volume: number) => void;
}

export function Inspector({ clip, index, fps, onVolume }: InspectorProps) {
  // a chave por clipe reinicia os campos quando a seleção muda (evita volume obsoleto)
  return (
    <InspectorBody
      key={clip?.id ?? 'none'}
      clip={clip}
      index={index}
      fps={fps}
      onVolume={onVolume}
    />
  );
}

function InspectorBody({ clip, index, fps, onVolume }: InspectorProps) {
  const [volume, setVolume] = useState<string>(clip ? String(clip.volume) : '1');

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
          className="w-24 rounded-md border border-border bg-bg px-2 py-1 text-text focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none"
        />
      </label>
    </div>
  );
}
