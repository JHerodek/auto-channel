// Estilos de texto disponíveis (F3-T17). As cores vêm só do brand kit, no render: aqui não há
// seletor livre de cor.
import type { TextPreset } from '../types';

export const TEXT_PRESETS: { value: TextPreset; labelKey: string; position: string }[] = [
  { value: 'title', labelKey: 'editor.text.preset.title', position: 'top-1/2 -translate-y-1/2' },
  { value: 'lower_third', labelKey: 'editor.text.preset.lowerThird', position: 'bottom-1' },
  { value: 'caption_top', labelKey: 'editor.text.preset.captionTop', position: 'top-1' },
];

/** Posição vertical de cada estilo sobre o quadro (espelha o compilador de render). */
export const PRESET_POSITION: Record<TextPreset, string> = {
  title: 'top-1/2 -translate-y-1/2',
  lower_third: 'bottom-6',
  caption_top: 'top-4',
};

/** O texto do render mede 7% da altura do quadro (`height × 0,07`); a prévia usa o mesmo fator. */
export const TEXT_HEIGHT_RATIO = 0.07;

/** Altura assumida antes de o quadro de prévia ser medido, em px. */
export const MIN_PREVIEW_HEIGHT = 160;
