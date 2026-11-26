// Criação de texto no cursor (F3-T17, passo 1): `add_text` com 2 s e o estilo escolhido.
import { useState } from 'react';

import { t } from '@/lib/i18n';

import { TEXT_MAX_LENGTH } from '../ops';
import type { TextPreset } from '../types';
import { PresetPicker } from './PresetPicker';

interface AddTextProps {
  onAdd: (text: string, preset: TextPreset) => void;
}

export function AddText({ onAdd }: AddTextProps) {
  const [text, setText] = useState('');
  const [preset, setPreset] = useState<TextPreset>('title');
  return (
    <form
      aria-label={t('editor.text.addForm')}
      className="flex flex-wrap items-end gap-3"
      onSubmit={(event) => {
        event.preventDefault();
        onAdd(text, preset);
        setText('');
      }}
    >
      <label className="flex flex-col gap-1 text-xs text-muted">
        {t('editor.text.field')}
        <input
          type="text"
          value={text}
          maxLength={TEXT_MAX_LENGTH}
          onChange={(event) => {
            setText(event.target.value);
          }}
          className="rounded-md border border-border bg-bg px-2 py-1 text-sm text-text"
        />
      </label>
      <PresetPicker value={preset} onChange={setPreset} />
      <button
        type="submit"
        disabled={text.trim() === ''}
        className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none disabled:opacity-50"
      >
        {t('editor.text.add')}
      </button>
    </form>
  );
}
