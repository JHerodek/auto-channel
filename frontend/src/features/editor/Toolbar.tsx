// Barra da timeline (F3-T16a passo 4; zoom de F3-T15a passo 2). A criação de texto fica em
// `text/AddText.tsx`.
import { t } from '@/lib/i18n';

export const BUTTON_CLASS =
  'rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none disabled:opacity-50';

interface ToolbarProps {
  splitTitle: string | null; // motivo que impede dividir agora, ou null
  canDelete: boolean;
  canUndo: boolean;
  canRedo: boolean;
  playing: boolean;
  zoom: number;
  onTogglePlay: () => void;
  onSplit: () => void;
  onDelete: () => void;
  onUndo: () => void;
  onRedo: () => void;
  onZoomIn: () => void;
  onZoomOut: () => void;
}

export function Toolbar(props: ToolbarProps) {
  const canSplit = props.splitTitle === null;
  return (
    <div
      role="toolbar"
      aria-label={t('editor.toolbar')}
      className="flex flex-wrap items-center gap-2"
    >
      <button
        type="button"
        aria-pressed={props.playing}
        onClick={props.onTogglePlay}
        className={BUTTON_CLASS}
      >
        {props.playing ? t('editor.action.pause') : t('editor.action.play')}
      </button>
      <span className="mx-1 h-5 w-px bg-border" aria-hidden="true" />
      <button
        type="button"
        onClick={props.onSplit}
        disabled={!canSplit}
        title={props.splitTitle ?? undefined}
        className={BUTTON_CLASS}
      >
        {t('editor.action.split')}
      </button>
      <button
        type="button"
        onClick={props.onDelete}
        disabled={!props.canDelete}
        className={BUTTON_CLASS}
      >
        {t('editor.action.delete')}
      </button>
      <button
        type="button"
        onClick={props.onUndo}
        disabled={!props.canUndo}
        className={BUTTON_CLASS}
      >
        {t('editor.action.undo')}
      </button>
      <button
        type="button"
        onClick={props.onRedo}
        disabled={!props.canRedo}
        className={BUTTON_CLASS}
      >
        {t('editor.action.redo')}
      </button>
      <span className="mx-1 h-5 w-px bg-border" aria-hidden="true" />
      <button
        type="button"
        aria-label={t('editor.zoom.out')}
        onClick={props.onZoomOut}
        className={BUTTON_CLASS}
      >
        −
      </button>
      <span className="min-w-16 text-center text-xs text-muted" data-testid="zoom-label">
        {t('editor.zoom.label').replace('{zoom}', String(props.zoom).replace('.', ','))}
      </span>
      <button
        type="button"
        aria-label={t('editor.zoom.in')}
        onClick={props.onZoomIn}
        className={BUTTON_CLASS}
      >
        +
      </button>
    </div>
  );
}
