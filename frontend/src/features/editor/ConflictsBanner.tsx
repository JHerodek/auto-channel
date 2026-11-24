// Faixa de conflitos do último rebase (F3-T20, passo 4): edições que não couberam no render novo.
// Cada item tem texto (não só cor). "Descartar" limpa a lista depois de vista.
import { t } from '@/lib/i18n';

import type { TimelineConflict } from './types';

const KNOWN = new Set(['scene_removed', 'transition_orphan', 'trim_clamped', 'clip_missing']);

/** Texto do conflito; código desconhecido cai numa frase genérica. */
export function conflictText(conflict: TimelineConflict): string {
  return KNOWN.has(conflict.code)
    ? t(`editor.conflict.${conflict.code}`)
    : t('editor.conflict.generic');
}

export function ConflictsBanner({
  conflicts,
  onDismiss,
}: {
  conflicts: TimelineConflict[];
  onDismiss: () => void;
}) {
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
      <ul className="flex list-disc flex-col gap-1 pl-5">
        {conflicts.map((conflict, index) => (
          <li key={`${conflict.code}-${String(index)}`}>{conflictText(conflict)}</li>
        ))}
      </ul>
      <div>
        <button
          type="button"
          onClick={onDismiss}
          className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
        >
          {t('editor.conflict.dismiss')}
        </button>
      </div>
    </section>
  );
}
