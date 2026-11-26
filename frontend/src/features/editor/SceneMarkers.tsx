// Marcadores de cena na régua (F3-T15b, passo 4): um botão por clipe; clicar leva o cursor
// ao início da cena.
import { t } from '@/lib/i18n';

import { MARKER_ROW_HEIGHT, RULER_LABEL_HEIGHT } from './layout';
import { frameToPx } from './timelineMath';
import type { TimelineDoc } from './types';

interface SceneMarkersProps {
  doc: TimelineDoc;
  zoom: number;
  onSeek: (frame: number) => void;
}

export function SceneMarkers({ doc, zoom, onSeek }: SceneMarkersProps) {
  return (
    <div
      role="group"
      aria-label={t('editor.markers.group')}
      className="absolute inset-x-0"
      style={{ top: RULER_LABEL_HEIGHT, height: MARKER_ROW_HEIGHT }}
    >
      {doc.clips.map((clip, index) => (
        <button
          key={clip.id}
          type="button"
          data-testid="scene-marker"
          aria-label={`${t('editor.markers.goTo')} ${String(index + 1)}`}
          title={`${t('editor.markers.goTo')} ${String(index + 1)}`}
          onClick={() => {
            onSeek(clip.start_frame);
          }}
          className="absolute top-0 rounded-sm border border-border bg-surface px-1 text-[10px] leading-4 text-text hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none"
          style={{ left: frameToPx(clip.start_frame, zoom) + 2 }}
        >
          {t('editor.markers.scene')} {index + 1}
        </button>
      ))}
    </div>
  );
}
