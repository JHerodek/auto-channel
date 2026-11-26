// Ponto de junção entre dois clipes vizinhos (F3-T18, passo 1): "＋" quando não há transição
// e um losango quando já há. Clicar abre o seletor.
import { t } from '@/lib/i18n';

import { frameToPx } from '../timelineMath';

interface JunctionHandleProps {
  /** Posição (0-based) do clipe da esquerda; a junção é entre ele e o seguinte. */
  index: number;
  frame: number;
  zoom: number;
  kindLabel: string | null;
  active: boolean;
  onOpen: () => void;
}

export function JunctionHandle({
  index,
  frame,
  zoom,
  kindLabel,
  active,
  onOpen,
}: JunctionHandleProps) {
  const between = `${String(index + 1)} ${t('editor.transition.and')} ${String(index + 2)}`;
  const label =
    kindLabel === null
      ? `${t('editor.transition.add')} ${between}`
      : `${t('editor.transition.edit')} ${between}: ${kindLabel}`;
  return (
    <button
      type="button"
      data-testid="junction"
      aria-label={label}
      title={label}
      aria-pressed={active}
      onClick={onOpen}
      className="absolute top-1/2 z-10 flex size-5 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border border-border bg-surface text-xs leading-none text-text hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none aria-pressed:border-accent"
      style={{ left: frameToPx(frame, zoom) }}
    >
      <span aria-hidden="true">{kindLabel === null ? '＋' : '◆'}</span>
    </button>
  );
}
