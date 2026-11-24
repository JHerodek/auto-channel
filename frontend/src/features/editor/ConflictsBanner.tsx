// Faixa de conflitos do último rebase (F3-T20, passo 4): edições que não couberam no render novo.
// Cada item tem texto (não só cor) e ações: "Ir para o clipe" (quando há clipe) e "Aplicar mesmo
// assim" (só para aparo, que é refeito até o limite do clipe). "Descartar avisos" limpa a lista.
import { t } from '@/lib/i18n';

import type { TimelineConflict } from './types';

const KNOWN = new Set(['scene_removed', 'transition_orphan', 'trim_clamped', 'clip_missing']);
const BTN =
  'rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50';

/** Texto do conflito; código desconhecido cai numa frase genérica. */
export function conflictText(conflict: TimelineConflict): string {
  return KNOWN.has(conflict.code)
    ? t(`editor.conflict.${conflict.code}`)
    : t('editor.conflict.generic');
}

interface ConflictsBannerProps {
  conflicts: TimelineConflict[];
  onDismiss: () => void;
  onApply: (index: number) => void;
  onGoTo: (clipId: string) => void;
  busy?: boolean;
}

export function ConflictsBanner({
  conflicts,
  onDismiss,
  onApply,
  onGoTo,
  busy = false,
}: ConflictsBannerProps) {
  if (conflicts.length === 0) return null;
  return (
    <section
      aria-labelledby="conflicts-title"
      className="flex flex-col gap-2 rounded-md border border-border bg-surface-2 p-3 text-sm"
    >
      <h3 id="conflicts-title" className="font-medium">
        ⚠ {conflicts.length}{' '}
        {conflicts.length === 1 ? t('editor.conflict.one') : t('editor.conflict.many')}
      </h3>
      <ul className="flex flex-col gap-2">
        {conflicts.map((conflict, index) => (
          <li
            key={`${conflict.code}-${String(index)}`}
            className="flex flex-wrap items-center gap-2"
          >
            <span className="mr-auto">{conflictText(conflict)}</span>
            {conflict.clip !== undefined ? (
              <button
                type="button"
                disabled={busy}
                className={BTN}
                onClick={() => {
                  onGoTo(conflict.clip ?? '');
                }}
              >
                {t('editor.conflict.goTo')}
              </button>
            ) : null}
            {conflict.code === 'trim_clamped' ? (
              <button
                type="button"
                disabled={busy}
                className={BTN}
                onClick={() => {
                  onApply(index);
                }}
              >
                {t('editor.conflict.applyAnyway')}
              </button>
            ) : null}
          </li>
        ))}
      </ul>
      <div>
        <button type="button" disabled={busy} onClick={onDismiss} className={BTN}>
          {t('editor.conflict.dismiss')}
        </button>
      </div>
    </section>
  );
}
