// Barra da timeline (F3-T16a passo 4; F3-T17 passo 1; zoom de F3-T15a passo 2).
import { useState } from 'react';

import { t } from '@/lib/i18n';

import type { TextPreset } from './types';

export const TEXT_PRESETS: { value: TextPreset; labelKey: string }[] = [
  { value: 'title', labelKey: 'editor.text.preset.title' },
  { value: 'lower_third', labelKey: 'editor.text.preset.lowerThird' },
  { value: 'caption_top', labelKey: 'editor.text.preset.captionTop' },
];

interface ToolbarProps {
  splitTitle: string | null; // motivo que impede dividir agora, ou null
  canDelete: boolean;
  canUndo: boolean;
  canRedo: boolean;
  zoom: number;
  onSplit: () => void;
  onDelete: () => void;
  onUndo: () => void;
  onRedo: () => void;
  onZoomIn: () => void;
  onZoomOut: () => void;
  onAddText: (text: string, preset: TextPreset) => void;
}

export function Toolbar(props: ToolbarProps) {
  const [text, setText] = useState('');
  const [preset, setPreset] = useState<TextPreset>('title');
  const canSplit = props.splitTitle === null;
  return (
    <div
      role="toolbar"
      aria-label={t('editor.toolbar')}
      className="flex flex-wrap items-center gap-2"
    >
      <button
        type="button"
        onClick={props.onSplit}
        disabled={!canSplit}
        title={props.splitTitle ?? undefined}
        className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
      >
        {t('editor.action.split')}
      </button>
      <button
        type="button"
        onClick={props.onDelete}
        disabled={!props.canDelete}
        className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
      >
        {t('editor.action.delete')}
      </button>
      <button
        type="button"
        onClick={props.onUndo}
        disabled={!props.canUndo}
        className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
      >
        {t('editor.action.undo')}
      </button>
      <button
        type="button"
        onClick={props.onRedo}
        disabled={!props.canRedo}
        className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
      >
        {t('editor.action.redo')}
      </button>
      <span className="mx-1 h-5 w-px bg-border" aria-hidden="true" />
      <button
        type="button"
        aria-label={t('editor.zoom.out')}
        onClick={props.onZoomOut}
        className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
      >
        −
      </button>
      <span className="min-w-16 text-center text-xs text-muted" data-testid="zoom-label">
        {props.zoom} px/quadro
      </span>
      <button
        type="button"
        aria-label={t('editor.zoom.in')}
        onClick={props.onZoomIn}
        className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
      >
        +
      </button>
      <span className="mx-1 h-5 w-px bg-border" aria-hidden="true" />
      <form
        className="flex flex-wrap items-center gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          props.onAddText(text, preset);
          setText('');
        }}
      >
        <input
          type="text"
          aria-label={t('editor.text.field')}
          value={text}
          maxLength={80}
          onChange={(event) => {
            setText(event.target.value);
          }}
          className="rounded-md border border-border bg-bg px-2 py-1 text-sm text-text"
        />
        <select
          aria-label={t('editor.text.preset')}
          value={preset}
          onChange={(event) => {
            setPreset(event.target.value as TextPreset);
          }}
          className="rounded-md border border-border bg-bg px-2 py-1 text-sm text-text"
        >
          {TEXT_PRESETS.map((item) => (
            <option key={item.value} value={item.value}>
              {t(item.labelKey)}
            </option>
          ))}
        </select>
        <button
          type="submit"
          disabled={text.trim() === ''}
          className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
        >
          {t('editor.text.add')}
        </button>
      </form>
    </div>
  );
}
