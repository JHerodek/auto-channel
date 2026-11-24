// Edição do texto selecionado (F3-T17, passo 2): conteúdo (até 80 caracteres), estilo e duração
// (somente leitura aqui; apare as bordas na trilha). Cores só pelo brand kit.
import { useState } from 'react';

import { t } from '@/lib/i18n';

import { TEXT_MAX_LENGTH } from '../ops';
import { secondsLabel } from '../timelineMath';
import type { TextPreset, TimelineText } from '../types';
import { PresetPicker } from './PresetPicker';

interface TextInspectorProps {
  text: TimelineText;
  fps: number;
  onApply: (changes: { text: string; preset: TextPreset }) => void;
  onDelete: () => void;
}

export function TextInspector({ text, fps, onApply, onDelete }: TextInspectorProps) {
  // a chave por texto reinicia os campos quando a seleção muda
  return (
    <TextInspectorBody key={text.id} text={text} fps={fps} onApply={onApply} onDelete={onDelete} />
  );
}

function TextInspectorBody({ text, fps, onApply, onDelete }: TextInspectorProps) {
  const [value, setValue] = useState(text.text);
  const [preset, setPreset] = useState<TextPreset>(text.preset);
  const changed = value.trim() !== text.text || preset !== text.preset;
  return (
    <section
      aria-label={t('editor.text.inspector')}
      className="flex flex-col gap-3 rounded-md border border-border p-3 text-sm"
    >
      <h3 className="font-medium">{t('editor.text.inspector')}</h3>
      <label className="flex flex-col gap-1">
        {t('editor.text.field')}
        <input
          type="text"
          value={value}
          maxLength={TEXT_MAX_LENGTH}
          onChange={(event) => {
            setValue(event.target.value);
          }}
          className="rounded-md border border-border bg-bg px-2 py-1 text-text"
        />
      </label>
      <PresetPicker value={preset} onChange={setPreset} />
      <p className="text-muted">
        {t('editor.inspector.duration')}: {secondsLabel(text.frame_count, fps)}
      </p>
      <div className="flex gap-2">
        <button
          type="button"
          disabled={!changed || value.trim() === ''}
          onClick={() => {
            onApply({ text: value, preset });
          }}
          className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-text focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none disabled:opacity-50"
        >
          {t('editor.text.apply')}
        </button>
        <button
          type="button"
          onClick={onDelete}
          className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-danger-fg focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none"
        >
          {t('editor.text.delete')}
        </button>
      </div>
    </section>
  );
}
