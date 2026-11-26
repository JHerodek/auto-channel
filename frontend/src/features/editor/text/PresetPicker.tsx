// Escolha do estilo do texto, com miniatura de cada posição no quadro.
import { useId } from 'react';

import { t } from '@/lib/i18n';

import type { TextPreset } from '../types';
import { TEXT_PRESETS } from './presets';

interface PresetPickerProps {
  value: TextPreset;
  onChange: (preset: TextPreset) => void;
}

export function PresetPicker({ value, onChange }: PresetPickerProps) {
  const name = useId();
  return (
    <fieldset className="flex flex-wrap gap-2">
      <legend className="sr-only">{t('editor.text.preset')}</legend>
      {TEXT_PRESETS.map((preset) => (
        <label
          key={preset.value}
          className="flex cursor-pointer flex-col items-center gap-1 text-xs text-text"
        >
          <input
            type="radio"
            name={name}
            value={preset.value}
            checked={value === preset.value}
            onChange={() => {
              onChange(preset.value);
            }}
            className="peer sr-only"
          />
          <span
            aria-hidden="true"
            data-testid={`preset-thumb-${preset.value}`}
            className="relative block h-9 w-16 rounded border border-border bg-surface-2 peer-checked:border-accent peer-checked:ring-2 peer-checked:ring-accent peer-focus-visible:ring-2 peer-focus-visible:ring-accent"
          >
            <span className={`absolute inset-x-2 h-2 rounded-sm bg-muted ${preset.position}`} />
          </span>
          <span>{t(preset.labelKey)}</span>
        </label>
      ))}
    </fieldset>
  );
}
