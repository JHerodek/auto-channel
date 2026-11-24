// Texto sobre a prévia (F3-T17, passo 3): HTML/CSS com o mesmo tamanho relativo do render
// (`altura × 0,07`). É uma aproximação: o "Renderizar trecho" mostra o resultado fiel.
import { t } from '@/lib/i18n';

import { MIN_PREVIEW_HEIGHT, PRESET_POSITION, TEXT_HEIGHT_RATIO } from './presets';
import type { TimelineText } from '../types';

interface TextOverlayProps {
  /** Textos cujo intervalo contém o cursor. */
  texts: TimelineText[];
  /** Altura do quadro de prévia, em px. */
  height: number;
}

export function TextOverlay({ texts, height }: TextOverlayProps) {
  if (texts.length === 0) return null;
  const frameHeight = Number.isFinite(height) && height > 0 ? height : MIN_PREVIEW_HEIGHT;
  const fontSize = frameHeight * TEXT_HEIGHT_RATIO;
  return (
    <>
      {texts.map((text) => (
        <p
          key={text.id}
          data-testid="preview-text"
          className={`pointer-events-none absolute inset-x-4 px-3 text-center font-semibold text-on-accent ${PRESET_POSITION[text.preset]}`}
          style={{ fontSize }}
        >
          <span className="rounded bg-accent px-2 py-1">{text.text}</span>
        </p>
      ))}
      <p
        data-testid="preview-approx"
        className="pointer-events-none absolute right-2 bottom-1 rounded bg-surface/80 px-1 text-[10px] text-muted"
      >
        {t('editor.text.approx')}
      </p>
    </>
  );
}
